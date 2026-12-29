package dev.hyperbionic.lab;

import android.app.ForegroundServiceStartNotAllowedException;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.os.*;

/**
 * Same-UID discovery bridge, also accessible to the shell in the lab and preview (`adb shell content call --uri content://<pkg>.work ...`).
 *
 * Strictly enforces {@code Binder.getCallingUid() == Process.SHELL_UID || myUid()},
 * allowing the Mac CLI to obtain the WorkService loopback port and per-process 256-bit
 * bearer token on a non-debuggable (`android:debuggable="false"`) production APK without
 * `adb run-as` or `am instrument`.
 */
public final class WorkProvider extends ContentProvider {
    private static void enforceShellOrSelf() {
        int caller = Binder.getCallingUid();
        if (caller != android.os.Process.SHELL_UID && caller != android.os.Process.myUid()) {
            throw new SecurityException("Hyperbionic control restricted to shell or self");
        }
    }

    @Override public boolean onCreate() {
        return true;
    }

    @Override public Bundle call(String method, String arg, Bundle extras) {
        enforceShellOrSelf();
        Context ctx = getContext();
        if (ctx == null) throw new IllegalStateException("missing context");
        String session = extras != null ? extras.getString("session", "") : "";
        if (session.isEmpty() && arg != null) session = arg;

        Bundle out = new Bundle();
        if ("start".equals(method)) {
            WorkService svc = WorkService.INSTANCE;
            if (svc == null || svc.port() == 0) {
                Intent intent = new Intent(ctx, WorkService.class);
                try {
                    ctx.startForegroundService(intent);
                } catch (ForegroundServiceStartNotAllowedException blocked) {
                    out.putBoolean("needsAmStart", true);
                    return out;
                }
                svc = WorkService.awaitReady(10_000L);
            }
            if (svc == null || svc.port() == 0) {
                out.putString("error", "service did not start");
                return out;
            }
            try {
                svc.ensureSession(session);
            } catch (Exception e) {
                out.putString("error", e.toString());
                return out;
            }
            populateEndpoint(out, svc);
            return out;
        }
        if ("endpoint".equals(method)) {
            WorkService svc = WorkService.INSTANCE;
            if (svc != null && svc.port() != 0) {
                populateEndpoint(out, svc);
            } else {
                out.putBoolean("running", false);
            }
            return out;
        }
        if ("stop".equals(method)) {
            WorkService svc = WorkService.INSTANCE;
            if (svc != null) svc.stopSession(session);
            out.putBoolean("stopped", true);
            return out;
        }
        throw new IllegalArgumentException("unknown method: " + method);
    }

    private static void populateEndpoint(Bundle out, WorkService svc) {
        out.putBoolean("running", true);
        out.putInt("port", svc.port());
        out.putString("token", svc.token());
        out.putInt("pid", android.os.Process.myPid());
        out.putBoolean("foreground", svc.isForeground());
        out.putInt("dnsPort", svc.dnsPort());
        out.putString("image", svc.imageHash());
    }

    @Override public Cursor query(Uri u, String[] p, String s, String[] sa, String so) {
        enforceShellOrSelf();
        return null;
    }
    @Override public String getType(Uri u) {
        enforceShellOrSelf();
        return null;
    }
    @Override public Uri insert(Uri u, ContentValues v) {
        enforceShellOrSelf();
        return null;
    }
    @Override public int delete(Uri u, String s, String[] sa) {
        enforceShellOrSelf();
        return 0;
    }
    @Override public int update(Uri u, ContentValues v, String s, String[] sa) {
        enforceShellOrSelf();
        return 0;
    }
}
