package dev.hyperbionic.lab;

import android.content.Context;
import java.io.*;
import org.json.JSONObject;

/** JNI entry points shared by the Android worker and the instrumented benchmark service. */
final class RuntimeService {
    private RuntimeService() {}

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

    static InputStream asset(Context context, String name) throws IOException {
        // AARs namespace both files. Existing lab images use the asset root.
        try {
            return context.getAssets().open("hyperbionic/" + name);
        } catch (FileNotFoundException legacy) {
            return context.getAssets().open(name);
        }
    }

    static JSONObject load(android.content.Context c) throws Exception {
        try (InputStream in = asset(c, "manifest.json");
            ByteArrayOutputStream data = new ByteArrayOutputStream()) {
            byte[] b = new byte[8192];
            for (int n; (n = in.read(b)) != -1;) data.write(b, 0, n);
            return new JSONObject(data.toString("UTF-8"));
        }
    }
}
