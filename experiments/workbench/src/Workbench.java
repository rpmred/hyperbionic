package dev.hyperbionic.lab;

import android.app.Instrumentation;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.*;
import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.Comparator;
import java.util.concurrent.*;
import org.json.*;

// Developer-only instrumentation. ADB clients come and go independently of the worker.
public final class Workbench extends Instrumentation {
    private static final String LAB = "dev.hyperbionic.lab";
    private Context app;
    private Path base, gen;
    private Workspace workspace;
    private String[] env;

    public void onCreate(Bundle args) {
        start();
    }

    private void runJob(Path job) throws Exception {
        String id = job.getFileName().toString();
        Path state = job.resolve("status");
        if (Files.exists(state)) {
            // A previous owner published the claim. Replaying could rerun a compiler.
            JSONObject old = new JSONObject(Files.readString(state));
            if (old.getString("state").equals("running"))
                Workspace.write(state, old.put("state", "interrupted").toString());
            return;
        }
        int seconds = Integer.parseInt(Workspace.read(job.resolve("seconds")).trim());
        if (seconds < 1 || seconds > 86400) throw new IOException("invalid deadline");
        PowerManager power = app.getSystemService(PowerManager.class);
        JSONObject row = new JSONObject().put("id", id).put("state", "running")
            .put("thermalStart", power.getCurrentThermalStatus());
        row.put("startedMs", System.currentTimeMillis()).put("timeoutSeconds", seconds)
            .put("workerPid", android.os.Process.myPid()).put("image", gen.getFileName().toString().substring(2));
        if (Files.exists(job.resolve("cancel"))) {
            Workspace.write(state, row.put("state", "cancelled").toString());
            return;
        }
        Workspace.write(state, row.toString());
        long token = SystemClock.elapsedRealtimeNanos();
        int[] s = new int[9];
        byte[] out = new byte[16384], err = new byte[16384];
        String[] argv = {"/opt/python/bin/python3", "-I", "/work/controller.py", id};
        String[] config = {app.getApplicationInfo().nativeLibraryDir, gen.toString()};
        ScheduledExecutorService watcher = Executors.newSingleThreadScheduledExecutor();
        int rc;
        try {
            workspace.begin(gen, id);
            watcher.scheduleWithFixedDelay(() -> {
                if (Files.exists(job.resolve("cancel"))) RuntimeService.interrupt(token);
            }, 0, 100, TimeUnit.MILLISECONDS);
            rc = RuntimeService.execute(token, 2, config, argv, env, seconds * 1000, false, s, out, err);
            workspace.end(gen, s[4] == 0);
            workspace.settle();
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
        Workspace.write(state, row.toString());
        if (s[4] != 0) throw new IOException("cleanup uncertain");
    }

    private void serve() throws Exception {
        JSONObject manifest = RuntimeService.load(app);
        if (app.getPackageManager().checkSignatures(app.getPackageName(), LAB)
            != PackageManager.SIGNATURE_MATCH) throw new IOException("lab signature mismatch");
        JSONArray vars = manifest.getJSONArray("env");
        env = new String[vars.length()];
        for (int i = 0; i < env.length; i++) env[i] = vars.getString(i);
        try (Workspace w = new Workspace(app, manifest.getString("image"), manifest.getLong("size"),
                 app.createPackageContext(LAB, 0))) {
            workspace = w;
            gen = w.workspace(true);
            Path work = gen.resolve("rootfs/work");
            try (InputStream src = app.getAssets().open("controller.py")) {
                Files.copy(src, work.resolve("controller.py"), StandardCopyOption.REPLACE_EXISTING);
            }
            Path jobs = Files.createDirectories(work.resolve(".jobs"));
            Path pending = Files.createDirectories(jobs.resolve(".pending"));
            Workspace.write(base.resolve("worker"), "ready " + android.os.Process.myPid());
            while (!Files.exists(base.resolve("stop"))) {
                // A submission is one rename, including its ready marker. Never
                // depend on a second ADB write to enqueue an accepted directory.
                File[] queue = jobs.toFile().listFiles(file ->
                    file.getName().matches("[A-Za-z0-9_-]{1,64}") &&
                    (new File(file, "ready").exists() || Files.exists(pending.resolve(file.getName()))));
                if (queue == null) throw new IOException("cannot read queue");
                Arrays.sort(queue, Comparator.comparingLong(File::lastModified).thenComparing(File::getName));
                for (File file : queue) {
                    if (Files.exists(base.resolve("stop"))) break;
                    runJob(file.toPath());
                    Files.deleteIfExists(file.toPath().resolve("ready"));
                    Files.deleteIfExists(pending.resolve(file.getName()));
                }
                SystemClock.sleep(750);
            }
            Files.delete(base.resolve("stop"));
        }
    }

    public void onStart() {
        app = getTargetContext();
        base = app.getFilesDir().toPath();
        try {
            Workspace.write(base.resolve("worker"), "starting");
            serve();
            Workspace.write(base.resolve("worker"), "stopped");
            finish(-1, new Bundle());
        } catch (Throwable problem) {
            android.util.Log.e("Workbench", "worker failed", problem);
            try {
                Workspace.write(base.resolve("worker"), "error " + problem);
            } catch (Exception ignored) {}
            finish(0, new Bundle());
        }
    }
}
