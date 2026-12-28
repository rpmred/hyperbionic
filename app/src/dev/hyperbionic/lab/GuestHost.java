package dev.hyperbionic.lab;

import android.app.*;
import android.content.*;
import android.os.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.JSONObject;

/** Explicit allowlist for the guest token. Never expose job control or arbitrary intents. */
final class GuestHost {
    private static final String CHANNEL = "guest_messages";
    private GuestHost() {}

    private static String text(JSONObject request, String name, int limit) {
        String value = request.optString(name, "");
        if (value.length() > limit) throw new IllegalArgumentException("too long");
        return value;
    }

    static Object call(WorkService service, OpenUrlActivity activity, JSONObject request)
            throws Exception {
        String cmd = request.getString("command");
        NotificationManager nm = service.getSystemService(NotificationManager.class);
        NotificationChannel channel = nm.getNotificationChannel(CHANNEL);
        boolean notifications = nm.areNotificationsEnabled()
            && (channel == null || channel.getImportance() != NotificationManager.IMPORTANCE_NONE);
        switch (cmd) {
            case "capabilities":
                return Map.ofEntries(Map.entry("version", 1), Map.entry("battery", true),
                    Map.entry("thermal", true), Map.entry("open", true),
                    Map.entry("graphics", true), Map.entry("notify", notifications),
                    Map.entry("share", activity != null), Map.entry("pick", activity != null),
                    Map.entry("clipboard", activity != null), Map.entry("gpuCheck", true),
                    Map.entry("present", activity != null && activity.displayEnabled));
            case "thermal":
                return Map.of("status", service.getSystemService(PowerManager.class).getCurrentThermalStatus());
            case "battery":
                BatteryManager battery = service.getSystemService(BatteryManager.class);
                return Map.of("percent", battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY),
                    "charging", battery.isCharging());
            case "graphics":
                return Map.of("gles", service.getSystemService(ActivityManager.class)
                        .getDeviceConfigurationInfo().getGlEsVersion(),
                    "hardwareCanvas", activity != null && activity.hardwareCanvas,
                    "present", activity != null && activity.displayEnabled);
            case "notify":
                if (!notifications) throw new SecurityException();
                nm.createNotificationChannel(new NotificationChannel(CHANNEL,
                    "Linux job messages", NotificationManager.IMPORTANCE_DEFAULT));
                nm.notify(4103, new Notification.Builder(service, CHANNEL)
                    .setSmallIcon(android.R.drawable.stat_notify_more)
                    .setContentTitle("Linux · " + text(request, "title", 120))
                    .setContentText(text(request, "text", 1024)).setAutoCancel(true).build());
                return Map.of("posted", true);
            case "pick":
            case "share":
            case "clipboard":
                if (activity == null) throw new SecurityException();
                String message = text(request, "text", 8192);
                CompletableFuture<Object> response = new CompletableFuture<>();
                activity.runOnUiThread(() -> activity.request(cmd, message, response));
                try {
                    return response.get(90, TimeUnit.SECONDS);
                } finally {
                    response.cancel(false);
                }
            default:
                throw new IllegalArgumentException("unknown command");
        }
    }
}
