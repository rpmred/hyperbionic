package dev.hyperbionic.lab;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Minimal foreground status & OAuth browser launch bridge Activity.
 *
 * Keeps all state strictly backed by the live in-process WorkService instance:
 * when visible, Android Background Activity Launch (BAL) permits WorkService to
 * immediately open Android Chrome for guest `xdg-open` OAuth flows without user taps.
 */
public final class OpenUrlActivity extends Activity {
    private TextView statusView;
    private TextView urlView;
    private Button openButton;
    private String currentUrl;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        int pad = Math.round(TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP, 20, getResources().getDisplayMetrics()));
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#111318"));
        root.setPadding(pad, pad * 2, pad, pad);
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            Insets sys = insets.getInsets(
                WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            v.setPadding(pad + sys.left, pad + sys.top, pad + sys.right, pad + sys.bottom);
            return insets;
        });

        TextView title = new TextView(this);
        title.setText("Hyperbionic Runtime");
        title.setTextColor(Color.WHITE);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);

        statusView = new TextView(this);
        statusView.setTextColor(Color.parseColor("#C7D0DC"));
        statusView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        statusView.setTypeface(Typeface.MONOSPACE);
        statusView.setPadding(0, pad / 2, 0, pad / 2);
        root.addView(statusView);

        urlView = new TextView(this);
        urlView.setTextColor(Color.parseColor("#8AB4F8"));
        urlView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        urlView.setTypeface(Typeface.MONOSPACE);
        urlView.setPadding(0, 0, 0, pad / 2);
        root.addView(urlView);

        openButton = new Button(this);
        openButton.setText("Open Requested URL in Browser");
        openButton.setVisibility(View.GONE);
        openButton.setOnClickListener(v -> {
            if (currentUrl != null && !currentUrl.isEmpty()) {
                launchBrowser(currentUrl);
            }
        });
        root.addView(openButton);
        setContentView(root);
    }

    @Override protected void onResume() {
        super.onResume();
        if (WorkService.INSTANCE == null) {
            startForegroundService(new Intent(this, WorkService.class));
        }
        WorkService.setForegroundActivity(this);
        refreshState();
    }

    @Override protected void onPause() {
        WorkService.clearForegroundActivity(this);
        super.onPause();
    }

    void refreshState() {
        runOnUiThread(() -> {
            WorkService svc = WorkService.INSTANCE;
            if (svc == null) {
                statusView.setText("Service starting...");
                urlView.setText("");
                currentUrl = null;
                openButton.setVisibility(View.GONE);
                return;
            }
            statusView.setText(
                "PID: " + android.os.Process.myPid()
                + "\nForeground: " + svc.isForeground()
                + "\nDNS port: " + svc.dnsPort()
                + "\nBrowser opens: " + svc.openUrlCount());
            String last = svc.lastOpenedUrl();
            currentUrl = last;
            if (last != null && !last.isEmpty()) {
                urlView.setText("Last URL:\n" + last);
                openButton.setVisibility(View.VISIBLE);
            } else {
                urlView.setText("Waiting for guest xdg-open requests.");
                openButton.setVisibility(View.GONE);
            }
        });
    }

    boolean launchBrowser(String url) {
        Intent view = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        view.addCategory(Intent.CATEGORY_BROWSABLE);
        view.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(view);
        return true;
    }
}
