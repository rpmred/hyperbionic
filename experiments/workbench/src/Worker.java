package dev.hyperbionic.lab;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.pm.PackageManager;
import android.os.*;
import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.Comparator;
import java.util.concurrent.*;
import org.json.*;

final class Worker {
    private static final String LAB = "dev.hyperbionic.lab";
    private static final String ID = "[A-Za-z0-9_][A-Za-z0-9_-]{0,63}";
    private final Context app;
    private final String session;
    private final boolean recovery;
    private final Path base;
    private Path gen, jobs, owner;
    private Workspace workspace;
    private String[] env;
    volatile boolean pause;

    Worker(Context app, String session, boolean recovery) {
        if (!session.isEmpty() && (session.length() > 32 || !session.matches(ID)))
            throw new IllegalArgumentException("invalid session");
        this.app = app;
        this.session = session;
        this.recovery = recovery;
        Path root = app.getFilesDir().toPath();
        base = session.isEmpty() ? root : root.resolve("s-" + session);
    }

    private String claim(Path job) throws Exception {
        String digest = Workspace.read(job.resolve("sha")).trim();
        if (!digest.matches("[a-f0-9]{64}")) throw new IOException("invalid digest");
        return "work:" + job.getFileName() + ":" + digest;
    }

    // A scheduled execution window can arrive after a long sleep. Count the
    // prior attempt through its last heartbeat, never the gap between workers.
    private long spent(Path job, JSONObject row) throws IOException {
        int attempt = row.optInt("attempt");
        if (attempt == 0) return 0;
        long used = Math.max(1000L, row.optLong("attemptRuntimeMs"));
        Path progress = job.resolve("progress");
        if (Files.exists(progress)) {
            try {
                JSONObject beat = new JSONObject(Files.readString(progress));
                if (beat.getInt("attempt") == attempt)
                    used = Math.max(used, beat.getLong("attemptElapsedMs"));
            } catch (JSONException | java.nio.charset.CharacterCodingException torn) {
                // Checkpoints live in events. The heartbeat is only an estimate.
            }
        }
        return row.optLong("priorMs") + used;
    }

    private boolean runJob(Path job) throws Exception {
        String id = job.getFileName().toString();
        Path state = job.resolve("status");
        int seconds = Integer.parseInt(Workspace.read(job.resolve("seconds")).trim());
        if (seconds < 1 || seconds > 86400) throw new IOException("invalid deadline");
        PowerManager power = app.getSystemService(PowerManager.class);
        long now = System.currentTimeMillis();
        JSONObject row;
        if (Files.exists(state)) {
            row = new JSONObject(Files.readString(state));
            if (!row.getString("state").equals("running")) {
                if (Files.exists(owner)) {
                    // Killed after committing the outcome but before closing the journal.
                    workspace.begin(gen, claim(job));
                    workspace.finish(gen);
                }
                return true;
            }
            if (!row.optBoolean("recovery") || !Files.exists(owner)
                || row.getInt("timeoutSeconds") != seconds)
                throw new IOException("unrecognized claim");
        } else {
            // The producer publishes by rename. Flush the accepted input and
            // both directories before the durable journal points at it.
            for (String file : new String[] {"request.zip", "sha", "seconds"}) {
                try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(
                         job.resolve(file), StandardOpenOption.WRITE)) {
                    channel.force(true);
                }
            }
            Workspace.sync(job);
            Workspace.sync(jobs);
            row = new JSONObject().put("id", id).put("state", "running")
                .put("thermalStart", power.getCurrentThermalStatus()).put("recovery", true)
                .put("startedMs", now).put("timeoutSeconds", seconds)
                .put("image", gen.getFileName().toString().substring(2));
        }
        long prior = spent(job, row);
        long left = seconds * 1000L - prior;
        boolean cancel = Files.exists(job.resolve("cancel"));
        String key = claim(job);
        Workspace.write(owner, key);
        workspace.begin(gen, key);
        if (cancel || left <= 0) {
            row.put("state", cancel ? "cancelled" : "timeout").put("finishedMs", now);
        } else {
            row.remove("attemptRuntimeMs");
            row.put("priorMs", prior).put("attempt", row.optInt("attempt") + 1).put("attemptMs", now)
                .put("workerPid", android.os.Process.myPid());
            Workspace.write(state, row.toString());
            if (!recovery) {
                try {
                    RecoveryService.arm(app, session, true);
                } catch (IOException | IllegalStateException unavailable) {
                    // A periodic check is already armed. One-shot quota is optional.
                    android.util.Log.w("Workbench", "early check unavailable", unavailable);
                }
            }
            JSONObject result = new JSONObject(row.toString());
            execute(job, result, (int)left, power);
            boolean killed = result.getString("state").equals("failed")
                && (result.getInt("signal") == 9 || (result.getInt("exit") == 137
                    && result.getString("stdout").trim().equals("stage-killed")));
            boolean preempted = pause && result.getString("state").equals("cancelled")
                && !Files.exists(job.resolve("cancel"));
            if (killed || preempted) {
                row.put("attemptRuntimeMs", result.getLong("ns") / 1000000);
                Workspace.write(state, row.toString());
                workspace.finish(gen);
                if (killed) SystemClock.sleep(1000L << Math.min(4, row.getInt("attempt") - 1));
                return false;
            }
            row = result;
        }
        Workspace.write(state, row.toString());
        workspace.finish(gen);
        return true;
    }

    private void execute(Path job, JSONObject row, int millis, PowerManager power) throws Exception {
        long token = SystemClock.elapsedRealtimeNanos();
        int[] s = new int[9];
        byte[] out = new byte[16384], err = new byte[16384];
        String[] argv = {"/opt/python/bin/python3", "-I", "/work/controller.py",
            job.getFileName().toString(), Integer.toString(row.getInt("attempt"))};
        String[] config = {app.getApplicationInfo().nativeLibraryDir, gen.toString()};
        ScheduledExecutorService watcher = Executors.newSingleThreadScheduledExecutor();
        int rc;
        try {
            watcher.scheduleWithFixedDelay(() -> {
                if (pause || Files.exists(job.resolve("cancel"))) RuntimeService.interrupt(token);
            }, 0, 100, TimeUnit.MILLISECONDS);
            rc = RuntimeService.execute(token, 2, config, argv, env, millis, false, s, out, err);
        } finally {
            watcher.shutdownNow();
        }
        String result = rc != 0 || s[4] != 0 ? "error" : s[2] != 0 ? "cancelled" :
            s[3] != 0 ? "timeout" : s[0] == 0 && s[1] == 0 ? "done" : "failed";
        if (s[0] == 130 && Files.exists(job.resolve("cancel")) && result.equals("failed"))
            result = "cancelled";
        row.put("finishedMs", System.currentTimeMillis());
        row.put("state", result).put("ns", SystemClock.elapsedRealtimeNanos() - token)
            .put("thermalEnd", power.getCurrentThermalStatus()).put("error", rc)
            .put("exit", s[0]).put("signal", s[1]).put("cleanup", s[4])
            .put("stderr", new String(err, 0, s[6], "UTF-8"))
            .put("stdout", new String(out, 0, s[5], "UTF-8"));
        if (s[4] != 0) {
            workspace.end(gen, false);
            Workspace.write(job.resolve("status"), row.toString());
            throw new IOException("cleanup uncertain");
        }
    }

    private void drain(String image) throws Exception {
        Path expected = base.resolve("g-" + image);
        jobs = expected.resolve("rootfs/work/.jobs");
        owner = expected.resolve("claim");
        String key = Files.exists(owner) ? Workspace.read(owner) : null;
        Path first = null;
        if (key != null) {
            String[] parts = key.split(":");
            if (parts.length != 3 || !parts[1].matches(ID)) throw new IOException("invalid owner");
            first = jobs.resolve(parts[1]);
            if (!key.equals(claim(first))) throw new IOException("request changed");
        }
        gen = workspace.workspace(true, key);
        try (InputStream src = app.getAssets().open("controller.py")) {
            Files.copy(src, gen.resolve("rootfs/work/controller.py"), StandardCopyOption.REPLACE_EXISTING);
        }
        Files.createDirectories(jobs);
        Path pending = Files.createDirectories(jobs.resolve(".pending"));
        if (!recovery) {
            RecoveryService.arm(app, session, false);
            Workspace.write(base.resolve("scheduled"), image);
        }
        Workspace.write(base.resolve("worker"), (recovery ? "recovering " : "ready ")
            + android.os.Process.myPid());
        while (!pause) {
            File[] queue = jobs.toFile().listFiles(file ->
                file.getName().matches(ID) &&
                (new File(file, "ready").exists() || Files.exists(pending.resolve(file.getName()))));
            if (queue == null) throw new IOException("cannot read queue");
            Arrays.sort(queue, Comparator.comparingLong(File::lastModified).thenComparing(File::getName));
            Path next = first != null ? first : queue.length == 0 ? null : queue[0].toPath();
            first = null;
            if (next == null) {
                if (Files.deleteIfExists(base.resolve("stop"))) {
                    Files.deleteIfExists(base.resolve("scheduled"));
                    RecoveryService.disarm(app, session);
                    return;
                }
                // Keep the periodic check armed until an explicit stop. An upload
                // started before a crash can still publish after this scan.
                if (recovery) return;
                SystemClock.sleep(750);
                continue;
            }
            if (!runJob(next)) {
                first = next;
                continue;
            }
            Files.deleteIfExists(next.resolve("ready"));
            Files.deleteIfExists(pending.resolve(next.getFileName()));
            Files.deleteIfExists(owner);
        }
    }

    void serve() throws Exception {
        JSONObject manifest = RuntimeService.load(app);
        if (app.getPackageManager().checkSignatures(app.getPackageName(), LAB)
            != PackageManager.SIGNATURE_MATCH) throw new IOException("lab signature mismatch");
        JSONArray vars = manifest.getJSONArray("env");
        env = new String[vars.length()];
        for (int i = 0; i < env.length; i++) env[i] = vars.getString(i);
        Files.createDirectories(base);
        String image = manifest.getString("image");
        Context storage = new ContextWrapper(app) {
            @Override public File getFilesDir() { return base.toFile(); }
        };
        try (Workspace w = new Workspace(storage, image, manifest.getLong("size"),
                 app.createPackageContext(LAB, 0))) {
            if (recovery && (!Files.exists(base.resolve("scheduled"))
                || !image.equals(Workspace.read(base.resolve("scheduled"))))) return;
            workspace = w;
            try {
                Workspace.write(base.resolve("worker"), "starting");
                drain(image);
                Workspace.write(base.resolve("worker"), pause ? "pending" : "stopped");
            } catch (Exception problem) {
                Workspace.write(base.resolve("worker"), "error " + problem);
                throw problem;
            }
        }
    }
}
