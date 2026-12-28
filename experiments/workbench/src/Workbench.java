package dev.hyperbionic.lab;

import android.app.Instrumentation;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.*;
import java.io.*;
import java.nio.file.*;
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
        if (Files.exists(state)) return;
        int seconds = Integer.parseInt(Workspace.read(job.resolve("seconds")).trim());
        if (seconds < 1 || seconds > 86400) throw new IOException("invalid deadline");
        PowerManager power = app.getSystemService(PowerManager.class);
        JSONObject row = new JSONObject().put("id", id).put("state", "running")
            .put("thermalStart", power.getCurrentThermalStatus());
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
                try (DirectoryStream<Path> stream = Files.newDirectoryStream(pending)) {
                    for (Path entry : stream) {
                        String id = entry.getFileName().toString();
                        if (!id.matches("[A-Za-z0-9_-]{1,64}")) throw new IOException("invalid job ID");
                        runJob(jobs.resolve(id));
                        Files.delete(entry);
                    }
                }
                SystemClock.sleep(200);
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
