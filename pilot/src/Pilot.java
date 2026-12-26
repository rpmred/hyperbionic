package dev.hyperbionic.pilot;

import android.app.Instrumentation;
import android.content.Context;
import android.os.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

public final class Pilot extends Instrumentation {
    private String engine;
    private int pairs;
    private File data, log;
    private String libs;
    private int failures;
    private PowerManager power;

    private static native int invoke(String libs, String data, String mode, int backend, int fd);

    @Override public void onCreate(Bundle args) {
        engine = args.getString("engine", "tawc");
        if (!engine.equals("tawc") && !engine.equals("shroot"))
            throw new IllegalArgumentException("Invalid engine");
        pairs = Integer.parseInt(args.getString("pairs","0"));
        if (pairs < 0 || pairs > 100) throw new IllegalArgumentException("Invalid pair count");
        start();
    }

    private void report(JSONObject row) {
        Bundle b = new Bundle();
        b.putString("record", row.toString());
        sendStatus(0, b);
    }

    private String run(String name, boolean direct, int pair, String expected) throws Exception {
        int rc;
        String output;
        long start = SystemClock.elapsedRealtimeNanos();
        int flags = ParcelFileDescriptor.MODE_CREATE | ParcelFileDescriptor.MODE_READ_WRITE |
                ParcelFileDescriptor.MODE_TRUNCATE;
        try (ParcelFileDescriptor file = ParcelFileDescriptor.open(log,flags)) {
            rc = invoke(libs, data.getAbsolutePath(), name, direct ? 0 : (engine.equals("tawc") ? 2 : 1), file.getFd());
        }
        try (FileInputStream in = new FileInputStream(log)) {
            byte[] buf = new byte[2048];
            int len = in.read(buf);
            output = new String(buf, 0, Math.max(len,0), StandardCharsets.UTF_8).trim();
        }
        boolean ok = rc == 0 && (expected == null || expected.equals(output));
        if (name.equals("missing")) ok = rc == -2 || rc == 127;
        if (name.equals("child")) ok = rc == 42;
        if (name.equals("wait")) ok = rc == 0 && output.startsWith("ready");
        long ns = SystemClock.elapsedRealtimeNanos() - start;
        if (!ok) failures++;
        report(new JSONObject().put("case",name).put("path",direct?"direct":engine)
                .put("pair",pair).put("ns",ns).put("rc",rc).put("ok",ok)
                .put("thermal",power.getCurrentThermalStatus()).put("out",output));
        return output;
    }

    private void execute() throws Exception {
        Context c = getTargetContext();
        System.loadLibrary("hb");
        libs = c.getApplicationInfo().nativeLibraryDir;
        // Key persisted outputs by engine and exact rootfs contents.
        java.security.MessageDigest hash = java.security.MessageDigest.getInstance("SHA-256");
        try (InputStream source = c.getAssets().open("rootfs.tar")) {
            byte[] buf = new byte[65536];
            for (int n; (n=source.read(buf))>0;) hash.update(buf,0,n);
        }
        String id = String.format("%064x", new java.math.BigInteger(1,hash.digest()));
        data = new File(c.getFilesDir(), engine + "-" + id);
        if (!data.isDirectory() && !data.mkdir()) throw new IOException("Workspace creation failed");
        log = new File(data,"output");
        power = c.getSystemService(PowerManager.class);
        report(new JSONObject().put("uid",android.os.Process.myUid()).put("model", Build.MODEL)
                .put("sdk",Build.VERSION.SDK_INT).put("target",c.getApplicationInfo().targetSdkVersion)
                .put("engine",engine).put("fixture",id).put("pairs",pairs).put("fingerprint",Build.FINGERPRINT));
        File image = new File(data,"image");
        boolean tawc = engine.equals("tawc");
        File store = new File(data,tawc ? "rootfs" : "store");
        boolean resume = store.isDirectory();
        if (!(tawc ? resume : image.exists())) {
            try (InputStream source = c.getAssets().open("rootfs.tar");
                 OutputStream dest = new FileOutputStream(new File(data,"rootfs.tar"))) {
                byte[] buf = new byte[65536];
                for (int n; (n=source.read(buf))>0;) dest.write(buf,0,n);
            }
            if (tawc) {
                File stage = java.nio.file.Files.createTempDirectory(data.toPath(),"unpack").toFile();
                // Only the locally generated, trusted asset is accepted.
                ProcessBuilder builder = new ProcessBuilder("/system/bin/tar", "-xf",
                        new File(data,"rootfs.tar").getPath(), "-C",stage.getPath());
                builder.redirectErrorStream(true).redirectOutput(log);
                java.lang.Process unpack = builder.start();
                if (!unpack.waitFor(30, java.util.concurrent.TimeUnit.SECONDS)) {
                    unpack.destroyForcibly();
                    throw new IOException("Fixture extraction timed out");
                }
                if (unpack.exitValue() != 0)
                    throw new IOException("tar failed " + new String(java.nio.file.Files.readAllBytes(log.toPath()), StandardCharsets.UTF_8));
                if (!stage.renameTo(store)) throw new IOException("Fixture publish failed");
            } else {
                run("import",false,-2,null);
                if (failures != 0) return;
            }
        }
        if (!resume && !tawc) {
            run("clone",false,-2,null);
            if (failures != 0) return;
        } else if (new File(data,"compiled").exists()) {
            run("answer",false,-3,"compiled=42");
        }
        run("hello",false,-2,"Hello, world!");
        run("go",false,-2,"reads=1024");
        run("compile",false,-2,"");
        if (run("answer",false,-2,"compiled=42").equals("compiled=42"))
            new File(data,"compiled").createNewFile();
        run("child",false,-2,null);
        run("missing",false,-2,null);
        run("wait",false,-2,null);
        run("setup",true,-2,"files=256");
        run("setup",false,-2,"files=256");
        for (String name : new String[]{"walk","tree","cpu"}) {
            String expected = name.equals("walk") ? "files=256" :
                    name.equals("tree") ? "children=8" : "cpu=132744266";
            for (int i = -1; i < pairs; i++) {
                int before = failures;
                boolean directFirst = (i & 1) == 0;
                run(name,directFirst,i,expected);
                run(name,!directFirst,i,expected);
                if (failures > before) break;
            }
        }
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try { execute(); }
        catch (Throwable t) { failures++; result.putString("exception", t.toString()); }
        result.putInt("failures",failures);
        finish(failures == 0 ? -1 : 0, result);
    }
}
