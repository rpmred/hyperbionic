package dev.hyperbionic.lab;

import android.content.Context;
import android.content.ContextWrapper;
import android.os.Bundle;
import java.io.File;
import java.io.IOException;
import java.nio.file.*;
import org.json.JSONObject;

/** Only the test worker may run these fixtures, under a separate disposable lease. */
final class FaultTest {
    private static final String HASH =
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";

    private static Path scratch(Context c) {
        return c.getFilesDir().toPath().resolve("fault-fixture");
    }

    private static Context fixture(Context app, Path dir) {
        return new ContextWrapper(app) {
            @Override
            public File getFilesDir() {
                return dir.toFile();
            }
        };
    }

    static int previousPid(Context c) throws Exception {
        return Integer.parseInt(Workspace.read(scratch(c).resolve("worker")));
    }

    static JSONObject record(String id, String out, int pid, boolean ok) throws Exception {
        return new JSONObject()
            .put("case", id)
            .put("ok", ok)
            .put("uid", android.os.Process.myUid())
            .put("pid", pid)
            .put("error", 0)
            .put("cleanup", 0)
            .put("out", out);
    }

    private static void storage(Context c) throws Exception {
        Path temp = Files.createTempDirectory(c.getCacheDir().toPath(), "hb-fault-");
        try (Workspace w = new Workspace(fixture(c, temp), HASH, 1)) {
            try {
                Workspace.space(1, 2);
                throw new IOException("incorrectly admitted low space");
            } catch (IOException e) {
                if (!e.getMessage().contains("insufficient"))
                    throw e;
            }
            Path finalDir = temp.resolve("g-" + HASH);
            Path stage = Files.createDirectory(temp.resolve("stage"));
            Files.createDirectories(stage.resolve("rootfs/usr/bin"));
            Files.createFile(stage.resolve("rootfs/usr/bin/probe"));
            try {
                w.publish(stage, finalDir, "wrong");
                throw new IOException("admitted incorrect hash");
            } catch (IOException e) {
                if (!e.getMessage().startsWith("invalid image"))
                    throw e;
            }
            if (Files.exists(finalDir))
                throw new IOException("partial publish");
            w.publish(stage, finalDir, HASH);
            // Simulate interruption between the generation rename and the active pointer.
            if (Files.exists(temp.resolve("active")) || !finalDir.equals(w.workspace(true))
                || !Workspace.read(temp.resolve("active")).equals("g-" + HASH))
                throw new IOException("publication reconciliation failed");
            w.begin(finalDir, "uncertain");
            w.end(finalDir, false);
            verifyQuarantine(w, true);
        } finally {
            try (java.util.stream.Stream<Path> files = Files.walk(temp)) {
                for (Path p :
                    files.sorted(java.util.Comparator.reverseOrder()).toArray(Path[] ::new))
                    Files.delete(p);
            }
        }
    }

    private static void verifyQuarantine(Workspace w, boolean linux) throws Exception {
        try {
            w.workspace(linux);
            throw new IOException("quarantine was not enforced");
        } catch (IOException e) {
            if (!e.getMessage().contains("requires inspection"))
                throw e;
        }
    }

    static Bundle run(Context c, String id) throws Exception {
        int pid = android.os.Process.myPid();
        String out;
        if ("faults.storage".equals(id)) {
            storage(c);
            out = "space digest publication quarantine=ok";
        } else {
            Path path = Files.createDirectories(scratch(c));
            try (Workspace w = new Workspace(fixture(c, path), HASH, 1)) {
                if ("faults.crash".equals(id)) {
                    if (!android.app.Application.getProcessName().equals(
                            c.getPackageName() + ":worker"))
                        throw new IOException("wrong test process");
                    Files.writeString(path.resolve("worker"), Integer.toString(pid));
                    w.workspace(false);
                    w.begin(path, id);
                    android.os.Process.killProcess(pid);
                    throw new IOException("worker did not terminate");
                }
                if (!"faults.recover".equals(id) || pid == previousPid(c))
                    throw new IOException("expected a fresh worker");
                verifyQuarantine(w, false);
                if (!Workspace.read(path.resolve("quarantine")).equals("interrupted faults.crash"))
                    throw new IOException("wrong job quarantined");
                Files.delete(path.resolve("worker"));
                Files.delete(path.resolve(Journal.NAME));
                Files.delete(path.resolve("quarantine"));
                w.workspace(false);
                out = "stale job quarantined in new worker";
            }
        }
        Bundle result = new Bundle();
        result.putString("record", record(id, out, pid, true).toString());
        return result;
    }
}
