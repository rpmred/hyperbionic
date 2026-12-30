package dev.hyperbionic.lab;

import android.app.*;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.Uri;
import android.os.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.json.*;

/**
 * Unified non-debuggable Android Foreground Service owning workspace sessions,
 * host-assisted guest DNS, and an authenticated loopback HTTP/1.1 control API.
 *
 * Eliminates the separate `android:debuggable="true"` Workbench APK, `adb run-as`,
 * `am instrument` worker hack, and duplicate Linux installation. Android may still suspend an active job.
 */
public final class WorkService extends Service {
    private static final String CHANNEL_ID = "hyperbionic_work";
    private static final String BROWSER_CHANNEL_ID = "hyperbionic_browser";
    private static final int NOTIF_ID = 4101;
    private static final int BROWSER_NOTIF_ID = 4102;
    private static final long MAX_UPLOAD_BYTES = ProjectStore.MAX_ARCHIVE_BYTES + (16L << 20);
    private static final long MAX_CONTROL_JSON_BYTES = 65536L;

    // PTY binary frame types for POST /v1/pty full-duplex streaming.
    private static final int PTY_STDIN = 1;
    private static final int PTY_STDOUT = 2;
    private static final int PTY_RESIZE = 3;
    private static final int PTY_EXIT = 4;
    private static final int PTY_CANCEL = 5;
    private static final int PTY_EOF = 6;

    static volatile WorkService INSTANCE;
    private static volatile OpenUrlActivity FOREGROUND_ACTIVITY;
    private static final Object START_LOCK = new Object();

    private String imageHash;
    private DnsProxy dnsProxy;
    private ServerSocket server;
    private int port;
    private String tokenHex;
    private byte[] tokenBytes;
    private String openUrlTokenHex;
    private byte[] openUrlTokenBytes;
    private volatile boolean foregroundActive;
    private volatile boolean shuttingDown;
    private final AtomicInteger openUrlSeq = new AtomicInteger(0);
    private final AtomicReference<Map<String, Object>> lastOpenUrl = new AtomicReference<>(null);

    private final ExecutorService httpPool = Executors.newCachedThreadPool(r -> {
        Thread t = new Thread(r, "hb-http");
        t.setDaemon(true);
        return t;
    });
    private final ConcurrentMap<String, SessionController> sessions = new ConcurrentHashMap<>();

    static WorkService awaitReady(long timeoutMs) {
        long deadline = SystemClock.elapsedRealtime() + timeoutMs;
        synchronized (START_LOCK) {
            while (INSTANCE == null || INSTANCE.port == 0) {
                long left = deadline - SystemClock.elapsedRealtime();
                if (left <= 0) return INSTANCE;
                try {
                    START_LOCK.wait(Math.min(left, 250L));
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    return INSTANCE;
                }
            }
            return INSTANCE;
        }
    }

    int port() { return port; }
    String token() { return tokenHex; }
    boolean isForeground() { return foregroundActive; }
    int dnsPort() { return dnsProxy != null ? dnsProxy.port() : 0; }
    String imageHash() { return imageHash; }
    String openUrlEndpoint() { return port > 0 ? "http://127.0.0.1:" + port + "/v1/open-url" : null; }
    String openUrlToken() { return openUrlTokenHex; }
    int openUrlCount() { return openUrlSeq.get(); }

    String lastOpenedUrl() {
        Map<String, Object> rec = lastOpenUrl.get();
        return rec != null ? String.valueOf(rec.get("url")) : null;
    }

    static void setForegroundActivity(OpenUrlActivity activity) {
        FOREGROUND_ACTIVITY = activity;
    }

    static void clearForegroundActivity(OpenUrlActivity activity) {
        if (FOREGROUND_ACTIVITY == activity) {
            FOREGROUND_ACTIVITY = null;
        }
    }

    @Override public void onCreate() {
        super.onCreate();
        try {
            imageHash = RuntimeService.load(this).getString("image");
            SecureRandom rng = new SecureRandom();
            byte[] raw = new byte[32];
            rng.nextBytes(raw);
            tokenHex = ProjectStore.hex(raw);
            tokenBytes = tokenHex.getBytes(StandardCharsets.US_ASCII);
            byte[] openRaw = new byte[32];
            rng.nextBytes(openRaw);
            openUrlTokenHex = ProjectStore.hex(openRaw);
            openUrlTokenBytes = openUrlTokenHex.getBytes(StandardCharsets.US_ASCII);
            try {
                dnsProxy = new DnsProxy();
            } catch (IOException e) {
                android.util.Log.w("Hyperbionic", "DNS proxy unavailable", e);
            }
            InetAddress lo = InetAddress.getByAddress(new byte[] {127, 0, 0, 1});
            server = new ServerSocket(0, 32, lo);
            port = server.getLocalPort();
            httpPool.execute(this::acceptLoop);
            synchronized (START_LOCK) {
                INSTANCE = this;
                START_LOCK.notifyAll();
            }
            OpenUrlActivity act = FOREGROUND_ACTIVITY;
            if (act != null) act.refreshState();
        } catch (Exception e) {
            android.util.Log.e("Hyperbionic", "WorkService init failed", e);
            stopSelf();
        }
    }

    private void promoteForeground() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && nm.getNotificationChannel(CHANNEL_ID) == null) {
            NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID, "Hyperbionic Runtime", NotificationManager.IMPORTANCE_LOW);
            ch.setDescription("Keeps active Linux/Android builds awake across Doze");
            nm.createNotificationChannel(ch);
        }
        Notification notif = new Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("Hyperbionic runtime active")
            .setContentText("Serving local workspaces and guest DNS")
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setOngoing(true)
            .build();
        startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        foregroundActive = true;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        promoteForeground();
        synchronized (START_LOCK) {
            START_LOCK.notifyAll();
        }
        return START_NOT_STICKY;
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }

    @Override public void onDestroy() {
        shuttingDown = true;
        synchronized (START_LOCK) {
            if (INSTANCE == this) INSTANCE = null;
        }
        for (SessionController sc : sessions.values()) sc.shutdown();
        try { if (server != null) server.close(); } catch (IOException ignored) {}
        if (dnsProxy != null) dnsProxy.close();
        httpPool.shutdownNow();
        foregroundActive = false;
        super.onDestroy();
    }

    SessionController ensureSession(String session) throws Exception {
        validateSession(session);
        SessionController sc = sessions.computeIfAbsent(session, SessionController::new);
        sc.ensureReady();
        return sc;
    }

    void stopSession(String session) {
        validateSession(session);
        SessionController sc = sessions.remove(session);
        if (sc != null) sc.requestStop();
        if (sessions.isEmpty()) {
            stopForeground(STOP_FOREGROUND_REMOVE);
            foregroundActive = false;
            stopSelf();
        }
    }

    private static void validateSession(String session) {
        if (session == null) throw new IllegalArgumentException("null session");
        if (!session.isEmpty() && (session.length() > 32 || !session.matches(WorkEngine.ID_PATTERN)))
            throw new IllegalArgumentException("invalid session");
    }

    private final class SessionController {
        final String session;
        final Path base;
        final Path jobsDir;
        private final Object lock = new Object();
        private boolean ready;
        private boolean wake;
        private boolean stopRequested;
        private Thread loopThread;
        private volatile WorkEngine activeEngine;
        private volatile String state = "starting";

        SessionController(String session) {
            this.session = session;
            Path root = getFilesDir().toPath();
            this.base = session.isEmpty() ? root : root.resolve("s-" + session);
            this.jobsDir = WorkEngine.resolveJobsDir(WorkService.this, session, imageHash);
        }

        String state() { return state; }

        synchronized void ensureReady() throws Exception {
            synchronized (lock) {
                if (ready && !stopRequested) return;
            }
            WorkEngine init = new WorkEngine(
                WorkService.this, session, false, dnsProxy, openUrlEndpoint(), openUrlToken());
            init.prepareWorkspace();
            synchronized (lock) {
                if (!ready) {
                    stopRequested = false;
                    state = "ready " + android.os.Process.myPid();
                    Workspace.writeUnflushed(base.resolve("worker"), state);
                    RecoveryService.arm(WorkService.this, session, false);
                    Workspace.write(base.resolve("scheduled"), imageHash);
                    wake = true;
                    loopThread = new Thread(this::runLoop, "hb-session-" + (session.isEmpty() ? "default" : session));
                    loopThread.setDaemon(true);
                    loopThread.start();
                    ready = true;
                }
            }
        }

        void notifyQueue() {
            synchronized (lock) {
                wake = true;
                lock.notifyAll();
            }
        }

        void cancelJob(String id) throws IOException {
            Path job = jobsDir.resolve(id);
            if (!Files.isRegularFile(job.resolve("request.zip")))
                throw new NoSuchFileException(id);
            Files.createFile(job.resolve("cancel"));
            WorkEngine eng = activeEngine;
            if (eng != null) eng.interruptJob(id);
        }

        void requestStop() {
            synchronized (lock) {
                stopRequested = true;
                wake = true;
                lock.notifyAll();
            }
        }

        void shutdown() {
            requestStop();
            WorkEngine eng = activeEngine;
            if (eng != null) {
                eng.pause = true;
                eng.interruptActive();
            }
        }

        private void runLoop() {
            while (true) {
                synchronized (lock) {
                    while (!wake && !stopRequested && !shuttingDown) {
                        try { lock.wait(2000L); } catch (InterruptedException e) { return; }
                    }
                    wake = false;
                }
                WorkEngine engine = new WorkEngine(
                    WorkService.this, session, false, dnsProxy, openUrlEndpoint(), openUrlToken());
                activeEngine = engine;
                try {
                    engine.drainOnce();
                    state = "ready " + android.os.Process.myPid();
                    Workspace.writeUnflushed(base.resolve("worker"), state);
                } catch (Workspace.Busy busy) {
                    // Another worker (e.g., RuntimeService or RecoveryService) holds the lease; retry shortly.
                    try { Thread.sleep(500L); } catch (InterruptedException e) { return; }
                    notifyQueue();
                } catch (Exception problem) {
                    android.util.Log.e("Hyperbionic", "session worker error", problem);
                    state = "error " + problem;
                    try { Workspace.writeUnflushed(base.resolve("worker"), state); } catch (IOException ignored) {}
                } finally {
                    activeEngine = null;
                }
                synchronized (lock) {
                    if (stopRequested || shuttingDown) {
                        try {
                            Files.deleteIfExists(base.resolve("scheduled"));
                            RecoveryService.disarm(WorkService.this, session);
                            state = "stopped";
                            Workspace.writeUnflushed(base.resolve("worker"), state);
                        } catch (Exception ignored) {
                        }
                        return;
                    }
                }
            }
        }
    }

    // --- Authenticated loopback HTTP/1.1 control server ---

    private void acceptLoop() {
        while (!shuttingDown) {
            try {
                Socket client = server.accept();
                httpPool.execute(() -> handleClient(client));
            } catch (IOException e) {
                if (shuttingDown) break;
            }
        }
    }

    private void handleClient(Socket sock) {
        try (Socket s = sock) {
            s.setSoTimeout(30_000);
            InputStream rawIn = new BufferedInputStream(s.getInputStream(), 65536);
            OutputStream out = new BufferedOutputStream(s.getOutputStream(), 65536);

            String requestLine = readLine(rawIn);
            if (requestLine == null || requestLine.isEmpty()) return;
            String[] parts = requestLine.split(" ");
            if (parts.length < 2) {
                sendJson(out, 400, Map.of("error", "malformed request"));
                return;
            }
            String method = parts[0];
            String fullTarget = parts[1];

            Map<String, String> headers = new HashMap<>();
            String line;
            while ((line = readLine(rawIn)) != null && !line.isEmpty()) {
                int colon = line.indexOf(':');
                if (colon > 0) {
                    headers.put(line.substring(0, colon).trim().toLowerCase(Locale.US),
                                line.substring(colon + 1).trim());
                }
            }

            String path = fullTarget;
            Map<String, String> query = new HashMap<>();
            int q = fullTarget.indexOf('?');
            if (q >= 0) {
                path = fullTarget.substring(0, q);
                parseQuery(fullTarget.substring(q + 1), query);
            }

            String authHeader = headers.get("authorization");
            boolean guestPost = "POST".equals(method) && ("/v1/open-url".equals(path)
                || "/v1/host".equals(path) || "/v1/present".equals(path) || "/v1/gpu-check".equals(path));
            if (!(authorized(authHeader) || (guestPost && authorizedOpenUrl(authHeader)))) {
                sendJson(out, 401, Map.of("error", "unauthorized"));
                return;
            }

            long contentLength = 0;
            if (headers.containsKey("content-length")) {
                contentLength = Long.parseLong(headers.get("content-length"));
                if (contentLength < 0 || contentLength > MAX_UPLOAD_BYTES) {
                    sendJson(out, 413, Map.of("error", "payload too large"));
                    return;
                }
            }

            String session = query.getOrDefault("session", "");
            dispatch(s, method, path, query, session, rawIn, contentLength, out);
        } catch (Exception e) {
            android.util.Log.w("Hyperbionic", "HTTP request error", e);
        }
    }

    private boolean authorized(String authHeader) {
        if (authHeader == null || !authHeader.startsWith("Bearer ")) return false;
        byte[] got = authHeader.substring(7).getBytes(StandardCharsets.US_ASCII);
        return MessageDigest.isEqual(tokenBytes, got);
    }

    private boolean authorizedOpenUrl(String authHeader) {
        if (authHeader == null || !authHeader.startsWith("Bearer ") || openUrlTokenBytes == null)
            return false;
        byte[] got = authHeader.substring(7).getBytes(StandardCharsets.US_ASCII);
        return MessageDigest.isEqual(openUrlTokenBytes, got);
    }

    private void dispatch(Socket sock, String method, String path, Map<String, String> query,
                          String session, InputStream body, long contentLength, OutputStream out)
                          throws Exception {
        try {
            if ("GET".equals(method) && "/v1/health".equals(path)) {
                SessionController sc = ensureSession(session);
                Map<String, Object> resp = new LinkedHashMap<>();
                resp.put("worker", sc.state());
                resp.put("pid", android.os.Process.myPid());
                resp.put("foreground", foregroundActive);
                resp.put("dnsPort", dnsPort());
                resp.put("image", imageHash);
                resp.put("session", session);
                resp.put("openUrlCount", (long) openUrlSeq.get());
                resp.put("foregroundActivity", FOREGROUND_ACTIVITY != null);
                sendJson(out, 200, resp);
                return;
            }
            if ("POST".equals(method) && "/v1/host".equals(path)) {
                if (contentLength < 1 || contentLength > MAX_CONTROL_JSON_BYTES) {
                    sendJson(out, 400, Map.of("error", "invalid host payload length"));
                    return;
                }
                try {
                    JSONObject req = new JSONObject(new String(readExact(body, (int)contentLength),
                        StandardCharsets.UTF_8));
                    Object result = GuestHost.call(this, FOREGROUND_ACTIVITY, req);
                    if (result instanceof byte[]) {
                        sendBytes(out, 200, "application/octet-stream", (byte[])result, Map.of());
                    } else {
                        sendBytes(out, 200, "application/json", CanonicalJson.encodeBytes(result), Map.of());
                    }
                } catch (SecurityException | CancellationException | TimeoutException denied) {
                    sendJson(out, 403, Map.of("error", "capability unavailable or declined"));
                } catch (IllegalArgumentException | JSONException invalid) {
                    sendJson(out, 400, Map.of("error", "invalid host command"));
                } catch (ExecutionException unavailable) {
                    sendJson(out, 409, Map.of("error", "request failed or file exceeds 8 MiB"));
                }
                return;
            }
            if ("POST".equals(method) && ("/v1/present".equals(path) || "/v1/gpu-check".equals(path))) {
                boolean check = "/v1/gpu-check".equals(path);
                OpenUrlActivity activity = FOREGROUND_ACTIVITY;
                if (!check && (activity == null || !activity.displayEnabled)) {
                    sendJson(out, 403, Map.of("error", "enable Linux display in the foreground"));
                    return;
                }
                if (contentLength < 12 || contentLength > 8 + 4 * 1920 * 1080) {
                    sendJson(out, 400, Map.of("error", "invalid frame size"));
                    return;
                }
                byte[] frame = readExact(body, (int)contentLength);
                if (!GuestGraphics.valid(frame)) {
                    sendJson(out, 400, Map.of("error", "invalid dimensions"));
                    return;
                }
                if (check) {
                    try {
                        sendJson(out, 200, GuestGraphics.probe(frame));
                    } catch (IllegalStateException unavailable) {
                        sendJson(out, 409, Map.of("error", "GLES round trip failed"));
                    }
                    return;
                }
                boolean shown = activity.present(frame);
                sendJson(out, shown ? 200 : 409, Map.of("presented", shown));
                return;
            }
            if ("POST".equals(method) && "/v1/open-url".equals(path)) {
                handleOpenUrl(body, contentLength, out);
                return;
            }
            if ("GET".equals(method) && "/v1/open-url".equals(path)) {
                Map<String, Object> rec = lastOpenUrl.get();
                if (rec == null) {
                    sendJson(out, 200, Map.of("count", 0L));
                } else {
                    sendJson(out, 200, rec);
                }
                return;
            }
            if ("POST".equals(method) && "/v1/pty".equals(path)) {
                handlePty(sock, session, body, contentLength, out);
                return;
            }
            if ("POST".equals(method) && "/v1/stop".equals(path)) {
                stopSession(session);
                sendJson(out, 200, Map.of("state", "stopping"));
                return;
            }
            if ("GET".equals(method) && "/v1/jobs".equals(path)) {
                SessionController sc = ensureSession(session);
                List<String> ids = new ArrayList<>();
                if (Files.isDirectory(sc.jobsDir)) {
                    try (DirectoryStream<Path> ds = Files.newDirectoryStream(sc.jobsDir)) {
                        for (Path p : ds) {
                            String name = p.getFileName().toString();
                            if (name.matches(WorkEngine.ID_PATTERN)) ids.add(name);
                        }
                    }
                }
                Collections.sort(ids);
                sendJson(out, 200, Map.of("jobs", ids));
                return;
            }

            if (path.startsWith("/v1/jobs/")) {
                String rest = path.substring("/v1/jobs/".length());
                String[] segs = rest.split("/");
                String id = segs[0];
                if (!id.matches(WorkEngine.ID_PATTERN)) {
                    sendJson(out, 400, Map.of("error", "invalid job id"));
                    return;
                }
                SessionController sc = ensureSession(session);

                if (segs.length == 1 && "POST".equals(method)) {
                    handleSubmit(sc, id, query, body, contentLength, out);
                    return;
                }
                if (segs.length == 2) {
                    String sub = segs[1];
                    if ("GET".equals(method) && "status".equals(sub)) {
                        handleStatus(sc, id, out);
                        return;
                    }
                    if ("GET".equals(method) && "events".equals(sub)) {
                        long start = Long.parseLong(query.getOrDefault("start", "0"));
                        Path jobDir = sc.jobsDir.resolve(id);
                        if (!Files.isDirectory(jobDir)) {
                            sendJson(out, 404, Map.of("error", "job not found"));
                            return;
                        }
                        byte[] lines = ActionLog.readVerifiedLines(jobDir, start);
                        sendBytes(out, 200, "text/plain; charset=utf-8", lines, Collections.emptyMap());
                        return;
                    }
                    if ("GET".equals(method) && "log".equals(sub)) {
                        long offset = Long.parseLong(query.getOrDefault("offset", "0"));
                        Path jobDir = sc.jobsDir.resolve(id);
                        if (!Files.isDirectory(jobDir)) {
                            sendJson(out, 404, Map.of("error", "job not found"));
                            return;
                        }
                        SegmentedLog.Slice slice = SegmentedLog.read(jobDir, offset);
                        sendBytes(out, 200, "application/octet-stream", slice.data,
                                  Map.of("X-Log-Start", Long.toString(slice.start)));
                        return;
                    }
                    if ("POST".equals(method) && "cancel".equals(sub)) {
                        try {
                            sc.cancelJob(id);
                        } catch (FileAlreadyExistsException ignored) {
                            WorkEngine eng = sc.activeEngine;
                            if (eng != null) eng.interruptJob(id);
                        } catch (NoSuchFileException missing) {
                            sendJson(out, 404, Map.of("error", "job not found"));
                            return;
                        }
                        sendJson(out, 200, Map.of("id", id, "cancelling", true));
                        return;
                    }
                    if ("GET".equals(method) && "artifact".equals(sub)) {
                        Path artifact = sc.jobsDir.resolve(id).resolve("artifact");
                        if (!Files.isRegularFile(artifact)) {
                            sendJson(out, 404, Map.of("error", "artifact not found"));
                            return;
                        }
                        String sha = ProjectStore.sha256(artifact);
                        sendFile(out, 200, "application/octet-stream", artifact,
                                 Map.of("X-Artifact-Sha256", sha));
                        return;
                    }
                }
            }
            sendJson(out, 404, Map.of("error", "not found"));
        } catch (IllegalArgumentException bad) {
            sendJson(out, 400, Map.of("error", String.valueOf(bad.getMessage())));
        } catch (Exception err) {
            android.util.Log.e("Hyperbionic", "dispatch failed for " + path, err);
            sendJson(out, 500, Map.of("error", err.toString()));
        }
    }

    private static byte[] readExact(InputStream in, int length) throws IOException {
        byte[] buf = new byte[length];
        int off = 0;
        while (off < length) {
            int n = in.read(buf, off, length - off);
            if (n < 0) throw new EOFException("unexpected eof");
            off += n;
        }
        return buf;
    }

    private void handleOpenUrl(InputStream body, long contentLength, OutputStream out) throws Exception {
        if (contentLength <= 0 || contentLength > MAX_CONTROL_JSON_BYTES) {
            sendJson(out, 400, Map.of("error", "invalid open-url payload length"));
            return;
        }
        JSONObject req = new JSONObject(new String(readExact(body, (int) contentLength), StandardCharsets.UTF_8));
        String url = UrlValidator.validateHttpUrl(req.optString("url", null));
        int seq = openUrlSeq.incrementAndGet();
        long openedAtMs = System.currentTimeMillis();

        Intent view = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
        view.addCategory(Intent.CATEGORY_BROWSABLE);
        view.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);

        boolean notificationPosted = false;
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null && nm.areNotificationsEnabled()) {
                if (nm.getNotificationChannel(BROWSER_CHANNEL_ID) == null) {
                    NotificationChannel ch = new NotificationChannel(
                        BROWSER_CHANNEL_ID, "Hyperbionic Browser OAuth", NotificationManager.IMPORTANCE_HIGH);
                    ch.setDescription("Opens browser sign-in URLs requested by Linux CLIs");
                    nm.createNotificationChannel(ch);
                }
                PendingIntent pi = PendingIntent.getActivity(
                    this, seq, view, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
                Notification notif = new Notification.Builder(this, BROWSER_CHANNEL_ID)
                    .setContentTitle("Open in browser")
                    .setContentText(url)
                    .setSmallIcon(android.R.drawable.ic_menu_compass)
                    .setAutoCancel(true)
                    .setContentIntent(pi)
                    .build();
                nm.notify(BROWSER_NOTIF_ID, notif);
                notificationPosted = true;
            }
        } catch (RuntimeException e) {
            android.util.Log.w("Hyperbionic", "browser notification failed", e);
        }

        boolean launchedFromActivity = false;
        boolean launchedDirect = false;
        String launchError = "";
        OpenUrlActivity act = FOREGROUND_ACTIVITY;
        if (act != null && !act.isFinishing() && !act.isDestroyed()) {
            CountDownLatch done = new CountDownLatch(1);
            AtomicReference<String> errRef = new AtomicReference<>("");
            act.runOnUiThread(() -> {
                try {
                    act.launchBrowser(url);
                } catch (RuntimeException e) {
                    errRef.set(e.toString());
                } finally {
                    done.countDown();
                }
            });
            if (done.await(2000L, TimeUnit.MILLISECONDS)) {
                launchError = errRef.get();
                launchedFromActivity = launchError.isEmpty();
            } else {
                launchError = "ui thread launch timed out";
            }
        } else {
            try {
                startActivity(view);
                launchedDirect = true;
            } catch (RuntimeException e) {
                launchError = e.toString();
            }
        }

        Map<String, Object> record = new LinkedHashMap<>();
        record.put("seq", (long) seq);
        record.put("url", url);
        record.put("openedAtMs", openedAtMs);
        record.put("launchedFromActivity", launchedFromActivity);
        record.put("launchedDirect", launchedDirect);
        record.put("notificationPosted", notificationPosted);
        record.put("launchError", launchError);
        lastOpenUrl.set(record);
        if (act != null) act.refreshState();
        sendJson(out, 200, record);
    }

    private static void writePtyFrame(OutputStream out, int type, byte[] payload, int len) throws IOException {
        synchronized (out) {
            byte[] hdr = new byte[5];
            hdr[0] = (byte) type;
            hdr[1] = (byte) ((len >>> 24) & 0xff);
            hdr[2] = (byte) ((len >>> 16) & 0xff);
            hdr[3] = (byte) ((len >>> 8) & 0xff);
            hdr[4] = (byte) (len & 0xff);
            out.write(hdr);
            if (len > 0) out.write(payload, 0, len);
            out.flush();
        }
    }

    private void handlePty(Socket sock, String session, InputStream body,
                           long contentLength, OutputStream out) throws Exception {
        if (contentLength <= 0 || contentLength > MAX_CONTROL_JSON_BYTES) {
            sendJson(out, 400, Map.of("error", "invalid pty request length"));
            return;
        }
        JSONObject req = new JSONObject(new String(readExact(body, (int) contentLength), StandardCharsets.UTF_8));
        String project = req.optString("project", "_exec");
        boolean direct = "direct".equals(req.optString("route", "linux"));
        int cols = Math.max(10, Math.min(500, req.optInt("cols", 80)));
        int rows = Math.max(4, Math.min(200, req.optInt("rows", 24)));
        int timeoutSec = Math.max(1, Math.min(86400, req.optInt("timeout", 600)));
        String term = req.optString("term", "xterm-256color");
        JSONArray rawArgv = req.getJSONArray("argv");
        List<String> argv = new ArrayList<>(rawArgv.length());
        for (int i = 0; i < rawArgv.length(); i++) argv.add(rawArgv.getString(i));

        ensureSession(session);
        WorkEngine engine = new WorkEngine(
            this, session, false, dnsProxy, openUrlEndpoint(), openUrlToken());
        WorkEngine.InteractiveSession interactive;
        try {
            interactive = engine.openInteractive(project, direct, argv, term);
        } catch (Workspace.Busy busy) {
            sendJson(out, 409, Map.of("error", "workspace busy"));
            return;
        } catch (Workspace.Quarantined q) {
            sendJson(out, 409, Map.of("error", String.valueOf(q.getMessage())));
            return;
        }

        try (WorkEngine.InteractiveSession leased = interactive) {
            WorkEngine.InteractiveSpec spec = leased.spec;
            int[] outFdAndErr = new int[2];
            int deadlineMs = (int) Math.min(Integer.MAX_VALUE, timeoutSec * 1000L);
            long ptyToken = SystemClock.elapsedRealtimeNanos();
            int rc = RuntimeService.startPty(
                ptyToken, spec.route, spec.config, spec.argv, spec.env, deadlineMs, cols, rows, outFdAndErr);
            if (rc != 0 || outFdAndErr[0] < 0) {
                sendJson(out, 500, Map.of("error", "startPty failed: " + rc));
                return;
            }

            ParcelFileDescriptor masterPfd = ParcelFileDescriptor.adoptFd(outFdAndErr[0]);
            sock.setSoTimeout(0);
            String hdr = "HTTP/1.1 200 OK\r\n"
                + "Content-Type: application/octet-stream\r\n"
                + "X-Hyperbionic-Pty: 1\r\n"
                + "Connection: close\r\n\r\n";
            out.write(hdr.getBytes(StandardCharsets.US_ASCII));
            out.flush();

            FileInputStream ptyIn = new FileInputStream(masterPfd.getFileDescriptor());
            FileOutputStream ptyOut = new FileOutputStream(masterPfd.getFileDescriptor());

            Thread outPump = new Thread(() -> {
                byte[] buf = new byte[8192];
                try {
                    for (int n; (n = ptyIn.read(buf)) != -1;) {
                        writePtyFrame(out, PTY_STDOUT, buf, n);
                    }
                } catch (IOException ignored) {
                }
            }, "hb-pty-out");
            outPump.setDaemon(true);
            outPump.start();

            Thread inPump = new Thread(() -> {
                byte[] fhdr = new byte[5];
                try {
                    while (true) {
                        int off = 0;
                        while (off < 5) {
                            int n = body.read(fhdr, off, 5 - off);
                            if (n < 0) {
                                RuntimeService.cancelPty(ptyToken);
                                return;
                            }
                            off += n;
                        }
                        int type = fhdr[0] & 0xff;
                        int len = ((fhdr[1] & 0xff) << 24)
                            | ((fhdr[2] & 0xff) << 16)
                            | ((fhdr[3] & 0xff) << 8)
                            | (fhdr[4] & 0xff);
                        if (len < 0 || len > 1_048_576) {
                            RuntimeService.cancelPty(ptyToken);
                            return;
                        }
                        byte[] payload = len > 0 ? readExact(body, len) : new byte[0];
                        if (type == PTY_STDIN) {
                            ptyOut.write(payload);
                            ptyOut.flush();
                        } else if (type == PTY_RESIZE && len == 4) {
                            int c = ((payload[0] & 0xff) << 8) | (payload[1] & 0xff);
                            int r = ((payload[2] & 0xff) << 8) | (payload[3] & 0xff);
                            RuntimeService.resizePty(masterPfd.getFd(), c, r);
                        } else if (type == PTY_CANCEL) {
                            RuntimeService.cancelPty(ptyToken);
                        } else if (type == PTY_EOF) {
                            ptyOut.write(0x04);
                            ptyOut.flush();
                        }
                    }
                } catch (IOException ignored) {
                    RuntimeService.cancelPty(ptyToken);
                }
            }, "hb-pty-in");
            inPump.setDaemon(true);
            inPump.start();

            int[] status = new int[5];
            try {
                RuntimeService.waitAndClosePty(ptyToken, status);
                try { outPump.join(2000L); } catch (InterruptedException ignored) { Thread.currentThread().interrupt(); }
                byte[] exitPayload = new byte[8];
                int exitCode = status[0];
                int signal = status[1];
                exitPayload[0] = (byte) ((exitCode >>> 24) & 0xff);
                exitPayload[1] = (byte) ((exitCode >>> 16) & 0xff);
                exitPayload[2] = (byte) ((exitCode >>> 8) & 0xff);
                exitPayload[3] = (byte) (exitCode & 0xff);
                exitPayload[4] = (byte) ((signal >>> 24) & 0xff);
                exitPayload[5] = (byte) ((signal >>> 16) & 0xff);
                exitPayload[6] = (byte) ((signal >>> 8) & 0xff);
                exitPayload[7] = (byte) (signal & 0xff);
                try {
                    writePtyFrame(out, PTY_EXIT, exitPayload, 8);
                } catch (IOException ignored) {
                }
            } finally {
                try { masterPfd.close(); } catch (IOException ignored) {}
                try { sock.shutdownInput(); } catch (IOException ignored) {}
                try { inPump.join(1000L); } catch (InterruptedException ignored) { Thread.currentThread().interrupt(); }
            }
        }
    }

    private void handleSubmit(SessionController sc, String id, Map<String, String> query,
                              InputStream body, long contentLength, OutputStream out) throws Exception {
        int seconds = Integer.parseInt(query.getOrDefault("seconds", "600"));
        String expectedSha = query.getOrDefault("sha", "");
        if (seconds < 1 || seconds > 86400 || !expectedSha.matches("[a-f0-9]{64}")) {
            sendJson(out, 400, Map.of("error", "invalid seconds or sha"));
            return;
        }
        Files.createDirectories(sc.jobsDir);
        Path tmp = Files.createTempDirectory(sc.jobsDir, ".incoming.");
        try {
            Path zipPath = tmp.resolve("request.zip");
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            long remaining = contentLength;
            byte[] buf = new byte[65536];
            try (OutputStream fileOut = Files.newOutputStream(zipPath, StandardOpenOption.CREATE_NEW)) {
                while (remaining > 0) {
                    int n = body.read(buf, 0, (int) Math.min(buf.length, remaining));
                    if (n < 0) throw new EOFException("truncated upload");
                    fileOut.write(buf, 0, n);
                    md.update(buf, 0, n);
                    remaining -= n;
                }
            }
            String actualSha = ProjectStore.hex(md.digest());
            if (!actualSha.equals(expectedSha)) {
                sendJson(out, 400, Map.of("error", "sha256 mismatch"));
                return;
            }
            Files.writeString(tmp.resolve("seconds"), seconds + "\n", StandardCharsets.UTF_8);
            Files.writeString(tmp.resolve("sha"), actualSha + "\n", StandardCharsets.UTF_8);
            Files.createFile(tmp.resolve("ready"));

            JobPublication.Result published = JobPublication.publish(tmp, sc.jobsDir.resolve(id), actualSha, seconds);
            if (published == JobPublication.Result.CREATED) tmp = null;
            if (published == JobPublication.Result.CONFLICT) {
                sendJson(out, 409, Map.of("error", "job id already used for a different request"));
                return;
            }
        } finally {
            if (tmp != null) ProjectStore.deleteTree(tmp);
        }
        sc.notifyQueue();
        sendJson(out, 200, Map.of("id", id, "state", "queued"));
    }

    private void handleStatus(SessionController sc, String id, OutputStream out) throws Exception {
        Path jobDir = sc.jobsDir.resolve(id);
        if (!Files.isRegularFile(jobDir.resolve("request.zip"))) {
            sendJson(out, 404, Map.of("error", "job not found"));
            return;
        }
        Path statusFile = jobDir.resolve("status");
        JSONObject status = Files.isRegularFile(statusFile)
            ? new JSONObject(Files.readString(statusFile, StandardCharsets.UTF_8))
            : new JSONObject().put("state", "queued");
        status.put("id", id);
        status.put("foreground", foregroundActive);

        Path progressFile = jobDir.resolve("progress");
        if (Files.isRegularFile(progressFile)) {
            try {
                status.put("progress", new JSONObject(Files.readString(progressFile, StandardCharsets.UTF_8)));
            } catch (JSONException torn) {
                status.put("progressError", "unreadable heartbeat");
            }
        }
        String st = status.optString("state");
        if ("queued".equals(st) || "running".equals(st)) {
            status.put("worker", sc.state());
        }
        sendBytes(out, 200, "application/json",
                  status.toString().getBytes(StandardCharsets.UTF_8), Collections.emptyMap());
    }

    private static String readLine(InputStream in) throws IOException {
        ByteArrayOutputStream buf = new ByteArrayOutputStream(128);
        int b;
        while ((b = in.read()) != -1) {
            if (b == '\n') break;
            if (b != '\r') buf.write(b);
            if (buf.size() > 8192) throw new IOException("header line too long");
        }
        if (b == -1 && buf.size() == 0) return null;
        return buf.toString(StandardCharsets.US_ASCII.name());
    }

    private static void parseQuery(String raw, Map<String, String> out) {
        if (raw.isEmpty()) return;
        for (String pair : raw.split("&")) {
            int eq = pair.indexOf('=');
            if (eq < 0) out.put(decode(pair), "");
            else out.put(decode(pair.substring(0, eq)), decode(pair.substring(eq + 1)));
        }
    }

    private static String decode(String s) {
        return URLDecoder.decode(s, StandardCharsets.UTF_8);
    }

    private static void sendJson(OutputStream out, int code, Map<String, Object> body) throws IOException {
        sendBytes(out, code, "application/json",
                  CanonicalJson.encodeBytes(body), Collections.emptyMap());
    }

    private static void sendBytes(OutputStream out, int code, String contentType,
                                  byte[] body, Map<String, String> extraHeaders) throws IOException {
        StringBuilder hdr = new StringBuilder();
        hdr.append("HTTP/1.1 ").append(code).append(' ').append(reason(code)).append("\r\n");
        hdr.append("Content-Type: ").append(contentType).append("\r\n");
        hdr.append("Content-Length: ").append(body.length).append("\r\n");
        hdr.append("Connection: close\r\n");
        for (Map.Entry<String, String> e : extraHeaders.entrySet()) {
            hdr.append(e.getKey()).append(": ").append(e.getValue()).append("\r\n");
        }
        hdr.append("\r\n");
        out.write(hdr.toString().getBytes(StandardCharsets.US_ASCII));
        out.write(body);
        out.flush();
    }

    private static void sendFile(OutputStream out, int code, String contentType,
                                 Path file, Map<String, String> extraHeaders) throws IOException {
        long size = Files.size(file);
        StringBuilder hdr = new StringBuilder();
        hdr.append("HTTP/1.1 ").append(code).append(' ').append(reason(code)).append("\r\n");
        hdr.append("Content-Type: ").append(contentType).append("\r\n");
        hdr.append("Content-Length: ").append(size).append("\r\n");
        hdr.append("Connection: close\r\n");
        for (Map.Entry<String, String> e : extraHeaders.entrySet()) {
            hdr.append(e.getKey()).append(": ").append(e.getValue()).append("\r\n");
        }
        hdr.append("\r\n");
        out.write(hdr.toString().getBytes(StandardCharsets.US_ASCII));
        byte[] buf = new byte[65536];
        try (InputStream in = Files.newInputStream(file)) {
            for (int n; (n = in.read(buf)) != -1;) out.write(buf, 0, n);
        }
        out.flush();
    }

    private static String reason(int code) {
        switch (code) {
            case 200: return "OK";
            case 400: return "Bad Request";
            case 401: return "Unauthorized";
            case 403: return "Forbidden";
            case 404: return "Not Found";
            case 409: return "Conflict";
            case 413: return "Payload Too Large";
            default: return "Error";
        }
    }
}
