package dev.hyperbionic.lab;

import android.app.job.*;
import android.content.ComponentName;
import android.content.Context;
import android.os.PersistableBundle;
import java.io.IOException;
import java.util.concurrent.*;

// Each session has a persisted periodic safety net and one earlier check for a new job.
// Neither requires a live host or a resident second process.
public final class RecoveryService extends JobService {
    private static final int PERIODIC = 1, EARLY = 2;
    private final ExecutorService queue = Executors.newSingleThreadExecutor();
    private final ConcurrentMap<JobParameters, Worker> runs = new ConcurrentHashMap<>();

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
            .setPersisted(true).setExtras(extras);
        if (early) job.setMinimumLatency(15000).setOverrideDeadline(60000);
        else job.setPeriodic(15 * 60 * 1000L);
        if (scheduler.schedule(job.build()) != JobScheduler.RESULT_SUCCESS)
            throw new IOException("could not schedule recovery");
    }

    static void disarm(Context app, String session) {
        scheduler(app, session).cancelAll();
    }

    @Override public boolean onStartJob(JobParameters params) {
        Worker worker = new Worker(this, params.getExtras().getString("session", ""), true);
        runs.put(params, worker);
        queue.execute(() -> {
            boolean retry = false;
            try {
                worker.serve();
            } catch (Workspace.Busy busy) {
                // The original owner is still running.
            } catch (Exception problem) {
                android.util.Log.e("Workbench", "recovery failed", problem);
                retry = true;
            } finally {
                if (runs.remove(params, worker)) jobFinished(params, retry);
            }
        });
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) {
        Worker worker = runs.remove(params);
        if (worker != null) worker.pause = true;
        return true;
    }

    @Override public void onDestroy() {
        queue.shutdown();
        super.onDestroy();
    }
}
