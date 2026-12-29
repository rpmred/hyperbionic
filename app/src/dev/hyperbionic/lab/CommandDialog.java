package dev.hyperbionic.lab;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.View;
import android.widget.*;
import dev.hyperbionic.Hyperbionic;
import dev.hyperbionic.Linux;
import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.*;

/** A local command surface. Never accept command text from an intent or the guest. */
final class CommandDialog {
    private final Activity activity;
    private final SharedPreferences prefs;
    private final ScheduledExecutorService io = Executors.newSingleThreadScheduledExecutor();
    private final AlertDialog dialog;
    private final EditText command;
    private final TextView output;
    private Linux linux;
    private String job;
    private long offset;
    private String tail = "";

    CommandDialog(Activity owner, int pad) {
        activity = owner;
        prefs = owner.getSharedPreferences("hyperbionic.commands", 0);
        job = prefs.getString("lastJob", null);

        LinearLayout form = new LinearLayout(owner);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(pad, pad / 2, pad, pad / 2);
        command = new EditText(owner);
        command.setTypeface(Typeface.MONOSPACE);
        command.setSingleLine();
        command.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        command.setHint("node --version");
        command.setSaveEnabled(false);
        form.addView(command);
        output = new TextView(owner);
        output.setTypeface(Typeface.MONOSPACE);
        output.setTextSize(13);
        output.setTextIsSelectable(true);
        output.setMinLines(5);
        output.setMaxLines(12);
        output.setMovementMethod(new android.text.method.ScrollingMovementMethod());
        output.setText("Preparing Linux…");
        form.addView(output);
        dialog = new AlertDialog.Builder(owner)
                .setTitle("Run in /work")
                .setView(form)
                .setPositiveButton("Run", null)
                .setNeutralButton("Cancel job", null)
                .setNegativeButton("Close", null)
                .create();
        dialog.setOnDismissListener(d -> io.shutdown());
    }

    void show() {
        dialog.show();
        render("Preparing Linux…", false, false);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String text = command.getText().toString();
            if (text.trim().isEmpty()) { command.setError("Enter a command"); return; }
            render("Submitting…", false, false);
            io.execute(() -> {
                try {
                    String next = Linux.newJobId();
                    // Save the ID before submission. A lost acknowledgement must not run it twice.
                    if (!prefs.edit().putString("lastJob", next).commit())
                        throw new IOException("Cannot save the job ID");
                    job = next;
                    offset = 0;
                    tail = "";
                    linux.exec(job, "_exec", List.of("/bin/sh", "-c", text), 86400);
                    poll();
                } catch (Exception e) { error(e); }
            });
        });
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
            v.setEnabled(false);
            io.execute(() -> {
                try { linux.cancel(job); }
                catch (Exception e) { error(e); }
            });
        });
        io.execute(() -> {
            try {
                linux = Hyperbionic.initialize(activity);
                if (job != null && linux.jobs().contains(job)) poll();
                else render("Ready · trusted shell commands only\nClosing this window leaves jobs running.", true, false);
            } catch (Exception e) { error(e); }
        });
    }

    void close() { dialog.dismiss(); }

    private void poll() {
        if (io.isShutdown()) return;
        try {
            Map<String, Object> status = linux.status(job);
            String state = (String)status.get("state");
            boolean active = "running".equals(state) || "queued".equals(state);
            Linux.Log log = linux.log(job, offset);
            if (log.offset > offset) tail = "[earlier output expired]\n";
            offset = log.next();
            tail += log.utf8();
            if (tail.length() > 8192) tail = tail.substring(tail.length() - 8192);
            String info = state + " · " + job.substring(0, 8);
            if (status.containsKey("exit")) info += " · exit " + status.get("exit");
            render(info + "\n" + tail, !active, active);
            if (active && !io.isShutdown()) io.schedule(this::poll, 600, TimeUnit.MILLISECONDS);
        } catch (Exception e) { error(e); }
    }

    private void error(Exception e) {
        render("Close and reopen to check the last job.\n" + e.getMessage(), false, false);
    }

    private void render(String text, boolean ready, boolean active) {
        activity.runOnUiThread(() -> {
            if (!dialog.isShowing()) return;
            output.setText(text);
            command.setEnabled(ready);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(ready);
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setVisibility(active ? View.VISIBLE : View.GONE);
            dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setEnabled(active);
        });
    }
}
