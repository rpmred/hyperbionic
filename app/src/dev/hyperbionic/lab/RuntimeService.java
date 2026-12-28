package dev.hyperbionic.lab;

import android.app.Service;
import android.content.Intent;
import android.os.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.concurrent.*;
import org.json.*;

public final class RuntimeService extends Service {
    static {
        System.loadLibrary("hb");
    }
    private static native int execute(long token, int route, String[] paths, String[] args,
        String[] env, int deadline, boolean cancelReady, int[] status, byte[] out, byte[] err);
    private static native void interrupt(long token);
    private final ExecutorService queue =
        new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(8));
    private JSONObject manifest;
    private Workspace workspace;
    private AndroidResolver resolver;
    private String libs;
    static final int RUN = 1, STOP = 2;
    static final long SETTLE_MS = 250;
    private final Handler main = new Handler(Looper.getMainLooper());
    // These two are the queue's.
    private long lastEnd;
    private boolean settling;

    static JSONObject load(android.content.Context c) throws Exception {
        try (InputStream in = c.getAssets().open("manifest.json");
            ByteArrayOutputStream data = new ByteArrayOutputStream()) {
            byte[] b = new byte[8192];
            for (int n; (n = in.read(b)) != -1;) data.write(b, 0, n);
            return new JSONObject(data.toString("UTF-8"));
        }
    }

    private void open() throws Exception {
        if (workspace != null)
            return;
        manifest = load(this);
        libs = getApplicationInfo().nativeLibraryDir;
        workspace = new Workspace(this, manifest.getString("image"), manifest.getLong("size"));
    }

    private static String[] expand(JSONArray a, String lib, String dir) throws Exception {
        String[] result = new String[a.length()];
        for (int i = 0; i < result.length; i++)
            result[i] = a.getString(i).replace("@LIB@", lib).replace("@DATA@", dir);
        return result;
    }

    // Only the separately packaged developer build accepts a caller's argv.
    // No shell interpolation, direct ABI selection or host path expansion.
    private String[] developerArgs(String encoded) throws Exception {
        if (!"dev.hyperbionic.ultra".equals(getPackageName()) || encoded.length() > 48000)
            throw new IllegalArgumentException("Developer package required");
        byte[] raw = android.util.Base64.decode(encoded, android.util.Base64.URL_SAFE);
        JSONArray args = new JSONArray(new String(raw, StandardCharsets.UTF_8));
        if (args.length() == 0 || args.length() > 60)
            throw new IllegalArgumentException("Invalid argument count");
        String[] result = new String[args.length() + 4];
        result[0] = "/bin/sh";
        result[1] = "-c";
        result[2] = "cd /work && exec \"$@\"";
        result[3] = "hb";
        for (int i = 0; i < args.length(); i++) {
            String s = args.getString(i);
            if (s.indexOf(0) >= 0)
                throw new IllegalArgumentException("Invalid argument");
            result[i + 4] = s;
        }
        return result;
    }

    private Bundle run(String id, long token, String command) throws Exception {
        open();
        if (id.startsWith("faults."))
            return FaultTest.run(this, id);
        boolean developer = id.equals("ultra.exec") && command != null;
        JSONObject spec = manifest.getJSONObject("jobs").getJSONObject(id);
        int route = spec.getInt("route");
        Path gen = workspace.workspace(route == 2);
        String dir = gen.toString();
        String[] argv = developer ? developerArgs(command) : expand(spec.getJSONArray("argv"), libs, dir);
        String[] env = expand(spec.getJSONArray("env"), libs, dir);
        if (developer) {
            if (resolver == null)
                resolver = new AndroidResolver();
            env = java.util.Arrays.copyOf(env, env.length + 1);
            env[env.length - 1] = "HB_RESOLVER=" + resolver.name;
        }
        byte[] stdout = new byte[16384], stderr = new byte[16384];
        int[] s = new int[9];
        int ms = developer ? 600000 : spec.optInt("timeout", 30000);
        boolean record = route != 0;
        if (record)
            workspace.begin(gen, id);
        int rc = execute(token, route, new String[] {libs, dir}, argv, env, ms,
            spec.optBoolean("cancel"), s, stdout, stderr);
        if (record)
            workspace.end(gen, s[4] == 0);
        String out = new String(stdout, 0, s[5], StandardCharsets.UTF_8);
        String err = new String(stderr, 0, s[6], StandardCharsets.UTF_8);
        if (!developer) {
            out = out.trim();
            err = err.trim();
        }
        boolean ok = rc == 0 && s[4] == 0;
        if (developer)
            ok &= route == 2 && s[0] == 0 && s[1] == 0 && s[2] == 0 && s[3] == 0 && s[7] == 0 && s[8] == 0;
        else if (spec.optBoolean("cancel"))
            ok &= s[2] == 1 && s[3] == 0 && (s[1] == 15 || s[0] == 143) && out.equals("ready");
        else if (spec.optBoolean("expire"))
            ok &= s[3] == 1 && s[1] == 9;
        else if (spec.optBoolean("overflow"))
            ok &= s[0] == 0 && s[7] == 1 && s[8] == 1;
        else
            ok &= s[0] == spec.optInt("exit", 0) && s[1] == 0 && s[2] == 0 && s[3] == 0 && s[7] == 0
                && s[8] == 0
                && (spec.has("match") ? out.matches(spec.getString("match"))
                                      : out.equals(spec.optString("expect", "")));
        JSONObject row = new JSONObject()
                             .put("case", id)
                             .put("route", route)
                             .put("ok", ok)
                             .put("error", rc)
                             .put("exit", s[0])
                             .put("signal", s[1])
                             .put("cancel", s[2])
                             .put("timeout", s[3])
                             .put("cleanup", s[4])
                             .put("out", developer ? out : clip(out))
                             .put("err", developer ? err : clip(err))
                             .put("stdoutTruncated", s[7])
                             .put("stderrTruncated", s[8])
                             .put("uid", android.os.Process.myUid())
                             .put("pid", android.os.Process.myPid());
        Bundle response = new Bundle();
        response.putString("record", row.toString());
        return response;
    }

    private static String clip(String s) {
        return s.length() > 1400 ? s.substring(0, 1400) : s;
    }

    private static void respond(Messenger reply, long token, Bundle data) {
        data.putLong("token", token);
        Message m = Message.obtain();
        m.setData(data);
        try {
            reply.send(m);
        } catch (RemoteException ignored) {
        }
    }

    // A sync before each of many short jobs costs more than the jobs may.
    private void settleLater() {
        lastEnd = SystemClock.uptimeMillis();
        if (!settling)
            main.postDelayed(this::settle, SETTLE_MS);
        settling = true;
    }

    private void settle() {
        try {
            queue.execute(() -> {
                long left = lastEnd + SETTLE_MS - SystemClock.uptimeMillis();
                if (left > 0) {
                    main.postDelayed(this::settle, left);
                    return;
                }
                settling = false;
                try {
                    workspace.settle();
                } catch (IOException e) {
                    // The next job finds the record as it is, and stops if that's damaged.
                    android.util.Log.w("Hyperbionic", "job record", e);
                }
            });
        } catch (RejectedExecutionException e) {
            // Too many jobs are waiting, or the service has ended, which settles it too.
            if (!queue.isShutdown())
                main.postDelayed(this::settle, SETTLE_MS);
        }
    }

    private final Messenger port = new Messenger(new Handler(Looper.getMainLooper(), m -> {
        long token = m.getData().getLong("token");
        if (m.what == STOP) {
            interrupt(token);
            return true;
        }
        Messenger reply = m.replyTo;
        String id = m.getData().getString("job");
        String command = m.getData().getString("command");
        if (reply == null || m.what != RUN || id == null)
            return false;
        try {
            queue.execute(() -> {
                Bundle result;
                try {
                    result = run(id, token, command);
                } catch (Exception e) {
                    result = new Bundle();
                    result.putString("failure", e.toString());
                }
                respond(reply, token, result);
                if (workspace != null)
                    settleLater();
            });
        } catch (RejectedExecutionException e) {
            Bundle busy = new Bundle();
            busy.putString("failure", "worker busy");
            respond(reply, token, busy);
        }
        return true;
    }));
    @Override
    public IBinder onBind(Intent intent) {
        return port.getBinder();
    }
    @Override
    public void onDestroy() {
        queue.execute(() -> {
            if (resolver != null)
                try {
                    resolver.close();
                } catch (IOException ignored) {
                }
            if (workspace != null)
                try {
                    workspace.close();
                } catch (IOException ignored) {
                }
        });
        queue.shutdown();
        super.onDestroy();
    }
}
