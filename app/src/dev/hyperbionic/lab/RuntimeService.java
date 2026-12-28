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
    static native int execute(long token, int route, String[] paths, String[] args,
        String[] env, int deadline, boolean cancelReady, int[] status, byte[] out, byte[] err);
    static native int executeStream(long token, int route, String[] paths, String[] args,
        String[] env, int deadline, int outputFd, int[] status);
    static native int startPty(long token, int route, String[] paths, String[] args, String[] env,
        int deadline, int cols, int rows, int[] outFdAndErr);
    static native int resizePty(int masterFd, int cols, int rows);
    static native void cancelPty(long token);
    static native int waitAndClosePty(long token, int[] status);
    static native void interrupt(long token);
    private final ExecutorService queue =
        new ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, new ArrayBlockingQueue<>(8));
    private JSONObject manifest;
    private Workspace workspace;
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

    private Bundle run(String id, long token) throws Exception {
        open();
        if (id.startsWith("faults."))
            return FaultTest.run(this, id);
        JSONObject spec = manifest.getJSONObject("jobs").getJSONObject(id);
        int route = spec.getInt("route");
        Path gen = workspace.workspace(route == 2);
        String dir = gen.toString();
        String[] argv = expand(spec.getJSONArray("argv"), libs, dir);
        String[] env = expand(spec.getJSONArray("env"), libs, dir);
        byte[] stdout = new byte[16384], stderr = new byte[16384];
        int[] s = new int[9];
        int ms = spec.optInt("timeout", 30000);
        boolean record = route != 0;
        if (record)
            workspace.begin(gen, id);
        int rc = execute(token, route, new String[] {libs, dir}, argv, env, ms,
            spec.optBoolean("cancel"), s, stdout, stderr);
        if (record)
            workspace.end(gen, s[4] == 0);
        String out = new String(stdout, 0, s[5], StandardCharsets.UTF_8).trim();
        String err = new String(stderr, 0, s[6], StandardCharsets.UTF_8).trim();
        boolean ok = rc == 0 && s[4] == 0;
        if (spec.optBoolean("cancel"))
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
                             .put("out", clip(out))
                             .put("err", clip(err))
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
        if (reply == null || m.what != RUN || id == null)
            return false;
        try {
            queue.execute(() -> {
                Bundle result;
                try {
                    result = run(id, token);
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
