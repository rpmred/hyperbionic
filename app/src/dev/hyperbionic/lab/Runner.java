package dev.hyperbionic.lab;

import android.app.Instrumentation;
import android.content.*;
import android.os.*;
import java.util.concurrent.*;
import org.json.*;

public final class Runner extends Instrumentation implements ServiceConnection {
    private final CountDownLatch bound = new CountDownLatch(1);
    private final BlockingQueue<Bundle> replies = new LinkedBlockingQueue<>();
    private volatile Messenger service;
    private Messenger reply;
    private String suite;
    private String command;
    private int pairs, failures;
    private PowerManager power;

    @Override
    public void onCreate(Bundle args) {
        suite = args.getString("suite", "smoke");
        command = args.getString("command");
        if (command != null && !suite.equals("ultra.exec"))
            throw new IllegalArgumentException("Unexpected command");
        pairs = Integer.parseInt(args.getString("pairs", "0"));
        if (pairs < 0 || pairs > 100)
            throw new IllegalArgumentException("Invalid pair count");
        start();
    }
    @Override
    public void onServiceConnected(ComponentName name, IBinder binder) {
        service = new Messenger(binder);
        bound.countDown();
    }
    @Override
    public void onServiceDisconnected(ComponentName name) {
        service = null;
        Bundle error = new Bundle();
        error.putString("failure", "worker died");
        replies.offer(error);
    }

    private void report(JSONObject row) {
        Bundle b = new Bundle();
        b.putString("record", row.toString());
        sendStatus(0, b);
    }

    private void job(String id, int pair) throws Exception {
        long start = SystemClock.elapsedRealtimeNanos();
        Message m = Message.obtain(null, RuntimeService.RUN);
        m.replyTo = reply;
        m.getData().putLong("token", start);
        m.getData().putString("job", id);
        if (command != null)
            m.getData().putString("command", command);
        service.send(m);
        Bundle data = replies.poll(720, TimeUnit.SECONDS);
        long elapsed = SystemClock.elapsedRealtimeNanos() - start;
        if (data == null)
            throw new TimeoutException(id);
        JSONObject row;
        if (id.equals("faults.crash") && "worker died".equals(data.getString("failure"))) {
            row = FaultTest.record(
                id, "worker disconnected", FaultTest.previousPid(getTargetContext()), true);
        } else if (data.containsKey("failure"))
            row = new JSONObject()
                      .put("case", id)
                      .put("ok", false)
                      .put("failure", data.getString("failure"));
        else {
            if (data.getLong("token") != start)
                throw new IllegalStateException("mismatched response");
            row = new JSONObject(data.getString("record"));
        }
        if (!row.getBoolean("ok"))
            failures++;
        report(row.put("pair", pair)
                .put("ns", elapsed)
                .put("thermal", power.getCurrentThermalStatus()));
    }

    private void runSuite(Context c) throws Exception {
        JSONObject manifest = RuntimeService.load(c);
        power = c.getSystemService(PowerManager.class);
        report(new JSONObject()
                .put("suite", suite)
                .put("pairs", pairs)
                .put("model", Build.MODEL)
                .put("sdk", Build.VERSION.SDK_INT)
                .put("target", c.getApplicationInfo().targetSdkVersion)
                .put("uid", android.os.Process.myUid())
                .put("pid", android.os.Process.myPid())
                .put("fingerprint", Build.FINGERPRINT)
                .put("image", manifest.getString("image")));
        reply = new Messenger(new Handler(Looper.getMainLooper(), m -> {
            replies.add(m.getData());
            return true;
        }));
        if (!c.bindService(new Intent(c, RuntimeService.class), this, Context.BIND_AUTO_CREATE))
            throw new IllegalStateException("bind failed");
        try {
            if (!bound.await(15, TimeUnit.SECONDS))
                throw new TimeoutException("bind");
            if (pairs > 0) {
                if (!suite.equals("direct") && !suite.equals("linux"))
                    throw new IllegalArgumentException(suite);
                job("baseline.setup", -2);
                job(suite + ".setup", -2);
                for (String op : new String[] {"walk", "tree", "cpu"}) {
                    for (int i = -1; i < pairs; i++) {
                        job(((i & 1) == 0 ? "baseline" : suite) + "." + op, i);
                        job(((i & 1) == 0 ? suite : "baseline") + "." + op, i);
                        if (failures > 0)
                            return;
                    }
                }
            } else {
                JSONArray list = manifest.getJSONObject("suites").optJSONArray(suite);
                if (list == null)
                    job(suite, -2);
                else
                    for (int i = 0; i < list.length(); i++) job(list.getString(i), -2);
            }
        } finally {
            // finish() kills the worker, which would leave its job record open.
            SystemClock.sleep(2 * RuntimeService.SETTLE_MS);
            c.unbindService(this);
        }
    }

    @Override
    public void onStart() {
        Bundle result = new Bundle();
        try {
            runSuite(getTargetContext());
        } catch (Throwable e) {
            failures++;
            result.putString("exception", e.toString());
        }
        result.putInt("failures", failures);
        finish(failures == 0 ? -1 : 0, result);
    }
}
