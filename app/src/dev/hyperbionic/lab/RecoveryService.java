package dev.hyperbionic.lab;

import android.app.job.*;
import android.content.ComponentName;
import android.content.Context;
import android.os.PersistableBundle;
import java.io.IOException;
import java.util.concurrent.*;

/**
 * Persisted JobScheduler safety net for interrupted or rebooted sessions.
 *
 * Fixes over the old experimental Workbench RecoveryService:
 *  - On Workspace.Busy during an EARLY one-shot check, retries with backoff instead
 *    of silently burning the early check while the dying worker is releasing its lock.
 *  - Distinguishes PermanentFailure / Workspace.Quarantined (retry=false) from transient
 *    IOErrors (retry=true) so quarantined workspaces never infinite-retry JobScheduler.
 *  - Waits (bounded 3 s) in onStopJob after signalling pause + child interrupt so the
 *    workspace file lease is released cleanly before JobScheduler finishes teardown.
 *  - Runs distinct --session recoveries concurrently using per-session locks instead of
 *    serializing all sessions onto one thread.
 */
public final class RecoveryService extends JobService {
    static final int PERIODIC = 1, EARLY = 2;
    private static final long STOP_WAIT_MS = 3_000L;

    private final ExecutorService pool = Executors.newCachedThreadPool(r -> {
        Thread t = new Thread(r, "hb-recovery");
        t.setDaemon(true);
        return t;
    });
    private final ConcurrentMap<String, Object> sessionLocks = new ConcurrentHashMap<>();
    private final ConcurrentMap<JobParameters, WorkEngine> runs = new ConcurrentHashMap<>();

    private static JobScheduler scheduler(Context app, String session) {
        return app.getSystemService(JobScheduler.class).forNamespace("work-" + session);
    }

    static void arm(Context app, String session, boolean early) throws IOException {
        JobScheduler scheduler = scheduler(app, session);
        int id = early ? EARLY : PERIODIC;
        if (scheduler.getPendingJob(id) != null) return;
        PersistableBundle extras = new PersistableBundle();
        extras.putString("session", session);
        JobInfo.Builder job = new JobInfo.Builder(id, new ComponentName(app, RecoveryService.class))
            .setPersisted(true)
            .setExtras(extras);
        if (early) {
            job.setMinimumLatency(15_000L)
               .setOverrideDeadline(60_000L)
               .setBackoffCriteria(15_000L, JobInfo.BACKOFF_POLICY_EXPONENTIAL);
        } else {
            job.setPeriodic(15 * 60 * 1000L);
        }
        if (scheduler.schedule(job.build()) != JobScheduler.RESULT_SUCCESS)
            throw new IOException("could not schedule recovery");
    }

    static void disarm(Context app, String session) {
        scheduler(app, session).cancelAll();
    }

    @Override public boolean onStartJob(JobParameters params) {
        String session = params.getExtras().getString("session", "");
        pool.execute(() -> {
            Object lock = sessionLocks.computeIfAbsent(session, k -> new Object());
            boolean retry = false;
            synchronized (lock) {
                DnsProxy dns = null;
                WorkEngine engine = null;
                try {
                    try {
                        dns = new DnsProxy();
                    } catch (IOException e) {
                        android.util.Log.w("Hyperbionic", "recovery DNS proxy unavailable", e);
                    }
                    engine = new WorkEngine(this, session, true, dns);
                    runs.put(params, engine);
                    engine.drainOnce();
                } catch (Workspace.Busy busy) {
                    // Don't burn the one-shot early check if the old worker is still exiting.
                    retry = params.getJobId() == EARLY;
                } catch (WorkEngine.PermanentFailure | Workspace.Quarantined fatal) {
                    android.util.Log.e("Hyperbionic", "recovery permanent failure", fatal);
                    retry = false;
                } catch (Exception problem) {
                    android.util.Log.e("Hyperbionic", "recovery transient failure", problem);
                    retry = true;
                } finally {
                    if (dns != null) dns.close();
                    if (engine == null || runs.remove(params, engine)) {
                        jobFinished(params, retry);
                    }
                }
            }
        });
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) {
        WorkEngine engine = runs.remove(params);
        if (engine != null) {
            engine.pause = true;
            engine.interruptActive();
            engine.awaitStopped(STOP_WAIT_MS);
        }
        return true;
    }

    @Override public void onDestroy() {
        for (WorkEngine e : runs.values()) {
            e.pause = true;
            e.interruptActive();
        }
        pool.shutdownNow();
        super.onDestroy();
    }
}
