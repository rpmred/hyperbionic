package dev.hyperbionic.lab;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.ClipboardManager;
import android.content.ClipData;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.widget.ImageView;
import android.widget.Switch;
import java.io.*;
import java.nio.*;
import java.util.Map;
import java.util.concurrent.*;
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
    private CommandDialog commands;
    private TextView statusView;
    private TextView urlView;
    private Button openButton;
    private String currentUrl;
    private CompletableFuture<Object> pending;
    private int pickerCode = 100;
    private ImageView display;
    volatile boolean displayEnabled, hardwareCanvas;

    // UI thread only. A timeout must not deliver an earlier selection to a later request.
    void request(String cmd, String text, CompletableFuture<Object> reply) {
        if (reply.isDone() || !hasWindowFocus() || (pending != null && !pending.isDone())) {
            reply.cancel(false);
            return;
        }
        pending = reply;
        try {
            if ("pick".equals(cmd)) {
                startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), ++pickerCode);
            } else if ("share".equals(cmd)) {
                startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND)
                    .setType("text/plain").putExtra(Intent.EXTRA_TEXT, text), "Share Linux text"));
                reply.complete(Map.of("chooser", true));
            } else {
                AlertDialog dialog = new AlertDialog.Builder(this)
                    .setMessage("Allow this Linux command to read the current clipboard text?")
                    .setNegativeButton("Cancel", (d, w) -> reply.cancel(false))
                    .setPositiveButton("Allow once", (d, w) -> {
                        if (reply.isDone()) return;
                        ClipData clip = getSystemService(ClipboardManager.class).getPrimaryClip();
                        CharSequence value = clip == null || clip.getItemCount() == 0 ? null
                            : clip.getItemAt(0).getText();
                        if (value == null || value.length() > 65536) reply.cancel(false);
                        else reply.complete(Map.of("text", value.toString()));
                    }).setOnCancelListener(d -> reply.cancel(false)).show();
                reply.whenComplete((v, e) -> runOnUiThread(dialog::dismiss));
            }
        } catch (RuntimeException error) {
            reply.completeExceptionally(error);
        }
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        CompletableFuture<Object> reply = pending;
        if (code != pickerCode || reply == null || reply.isDone()) return;
        if (result != RESULT_OK || data == null || data.getData() == null
                || !"content".equals(data.getData().getScheme())) {
            reply.cancel(false);
            return;
        }
        new Thread(() -> {
            try (InputStream input = getContentResolver().openInputStream(data.getData())) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buffer = new byte[16384];
                for (int n; !reply.isDone() && (n = input.read(buffer)) != -1;) {
                    if (bytes.size() + n > (8 << 20)) throw new IOException("file too large");
                    bytes.write(buffer, 0, n);
                }
                reply.complete(bytes.toByteArray());
            } catch (Exception e) {
                reply.completeExceptionally(e);
            }
        }, "hb-picked-file").start();
    }

    @Override protected void onDestroy() {
        if (commands != null) commands.close();
        if (pending != null) pending.cancel(false);
        displayEnabled = false;
        super.onDestroy();
    }

    synchronized boolean present(byte[] frame) throws Exception {
        ByteBuffer pixels = ByteBuffer.wrap(frame).order(ByteOrder.LITTLE_ENDIAN);
        int width = pixels.getInt(), height = pixels.getInt();
        int[] colors = new int[width * height];
        for (int i = 0; i < colors.length; i++) colors[i] = pixels.getInt() | 0xff000000;
        Bitmap image = Bitmap.createBitmap(colors, width, height, Bitmap.Config.ARGB_8888);
        FutureTask<Boolean> update = new FutureTask<>(() -> {
            if (!displayEnabled || !hasWindowFocus()) return false;
            display.setImageBitmap(image);
            hardwareCanvas = display.isHardwareAccelerated();
            return true;
        });
        runOnUiThread(update);
        return update.get(5, TimeUnit.SECONDS);
    }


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
        Button run = new Button(this);
        run.setText("Run Linux command");
        run.setOnClickListener(v -> {
            commands = new CommandDialog(this, pad);
            commands.show();
        });
        root.addView(run);
        Switch enable = new Switch(this);
        enable.setText("Show Linux display");
        enable.setTextColor(Color.WHITE);
        display = new ImageView(this);
        display.setScaleType(ImageView.ScaleType.FIT_CENTER);
        enable.setOnCheckedChangeListener((button, on) -> {
            displayEnabled = on;
            if (!on) display.setImageDrawable(null);
        });
        root.addView(enable);
        root.addView(display, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        display.post(() -> hardwareCanvas = display.isHardwareAccelerated());
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] { Manifest.permission.POST_NOTIFICATIONS }, 101);
        }
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == 101) refreshState();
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
            NotificationManager nm = getSystemService(NotificationManager.class);
            boolean notifEnabled = nm != null && nm.areNotificationsEnabled();
            statusView.setText(
                "PID: " + android.os.Process.myPid()
                + "\nForeground: " + svc.isForeground()
                + "\nDNS port: " + svc.dnsPort()
                + "\nNotifications: " + (notifEnabled ? "enabled" : "disabled")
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
