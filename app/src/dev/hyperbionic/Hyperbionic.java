package dev.hyperbionic;

import android.content.Context;
import android.net.Uri;
import android.os.Bundle;
import android.os.Looper;
import java.io.IOException;

/** Entry point for the Android application owning the runtime. No external credentials. */
public final class Hyperbionic {
    private Hyperbionic() {}

    public static Linux initialize(Context context) throws IOException {
        return initialize(context, null);
    }

    /** Initialize in a background thread while the calling app is visible. */
    public static Linux initialize(Context context, String session) throws IOException {
        if (Looper.myLooper() == Looper.getMainLooper())
            throw new IllegalStateException("initialize Hyperbionic on a background thread");
        String authority = context.getPackageName() + ".work";
        android.content.pm.ProviderInfo provider = context.getPackageManager()
                .resolveContentProvider(authority, 0);
        if (provider == null || provider.applicationInfo.uid != android.os.Process.myUid())
            throw new IOException("missing app-owned Hyperbionic provider");
        // The lab exposes a shell bridge and already stores its default workspace in filesDir.
        // The private library keeps the default under a dedicated subdirectory.
        if (session == null) session = provider.exported ? "" : "hyperbionic";
        if (!session.isEmpty()) JobArchive.id(session);
        if (session.length() > 32 || (session.isEmpty() && !provider.exported))
            throw new IllegalArgumentException("invalid session");
        Bundle extras = new Bundle();
        extras.putString("session", session);
        Bundle result = context.getContentResolver().call(Uri.parse("content://" + authority),
                "start", null, extras);
        if (result == null || !result.getBoolean("running"))
            throw new IOException(result == null ? "missing worker reply"
                    : result.getString("error", "start from a visible activity"));
        return new Linux(result.getInt("port"), result.getString("token"), session);
    }
}
