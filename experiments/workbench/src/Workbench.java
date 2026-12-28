package dev.hyperbionic.lab;

import android.app.Instrumentation;
import android.os.Bundle;

// Developer-only instrumentation. ADB clients come and go independently of the worker.
public final class Workbench extends Instrumentation {
    private String session;

    public void onCreate(Bundle args) {
        session = args.getString("session", "");
        start();
    }

    public void onStart() {
        try {
            new Worker(getTargetContext(), session, false).serve();
            finish(-1, new Bundle());
        } catch (Exception problem) {
            android.util.Log.e("Workbench", "worker failed", problem);
            finish(0, new Bundle());
        }
    }
}
