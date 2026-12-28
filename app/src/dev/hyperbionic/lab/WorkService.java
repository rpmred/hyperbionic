package dev.hyperbionic.lab;

import android.app.*;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/**
 * Unified non-debuggable Android Foreground Service owning workspace sessions,
 * host-assisted guest DNS, and an authenticated loopback HTTP/1.1 control API.
 *
 * Eliminates the separate `android:debuggable="true"` Workbench APK, `adb run-as`,
 * `am instrument` worker hack, duplicate 974 MiB rootfs, and 51.5% Doze suspend stalls.
 */
public final class WorkService extends Service {
    private static final String CHANNEL_ID = "hyperbionic_work";
    private static final int NOTIF_ID = 4101;
    private static final long MAX_UPLOAD_BYTES = ProjectStore.MAX_ARCHIVE_BYTES + (16L << 20);

    static volatile WorkService INSTANCE;
    private static final Object START_LOCK = new Object();

    private String imageHash;
    private DnsProxy dnsProxy;
    private ServerSocket server;
    private int port;
    private String tokenHex;
    private byte[] tokenBytes;
    private volatile boolean foregroundActive;
    private volatile boolean shuttingDown;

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

    @Override public void onCreate() {
        super.onCreate();
        try {
            imageHash = RuntimeService.load(this).getString("image");
            byte[] raw = new byte[32];
            new SecureRandom().nextBytes(raw);
            tokenHex = ProjectStore.hex(raw);
            tokenBytes = tokenHex.getBytes(StandardCharsets.US_ASCII);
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

        void ensureReady() throws Exception {
            synchronized (lock) {
                if (ready && !stopRequested) return;
            }
            WorkEngine init = new WorkEngine(WorkService.this, session, false, dnsProxy);
            init.prepareWorkspace();
            synchronized (lock) {
                if (!ready) {
                    ready = true;
                    stopRequested = false;
                    state = "ready " + android.os.Process.myPid();
                    Workspace.writeUnflushed(base.resolve("worker"), state);
                    RecoveryService.arm(WorkService.this, session, false);
                    Workspace.write(base.resolve("scheduled"), imageHash);
                    wake = true;
                    loopThread = new Thread(this::runLoop, "hb-session-" + (session.isEmpty() ? "default" : session));
                    loopThread.setDaemon(true);
                    loopThread.start();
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
                WorkEngine engine = new WorkEngine(WorkService.this, session, false, dnsProxy);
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

            if (!authorized(headers.get("authorization"))) {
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

            String path = fullTarget;
            Map<String, String> query = new HashMap<>();
            int q = fullTarget.indexOf('?');
            if (q >= 0) {
                path = fullTarget.substring(0, q);
                parseQuery(fullTarget.substring(q + 1), query);
            }
            String session = query.getOrDefault("session", "");
            dispatch(method, path, query, session, rawIn, contentLength, out);
        } catch (Exception e) {
            android.util.Log.w("Hyperbionic", "HTTP request error", e);
        }
    }

    private boolean authorized(String authHeader) {
        if (authHeader == null || !authHeader.startsWith("Bearer ")) return false;
        byte[] got = authHeader.substring(7).getBytes(StandardCharsets.US_ASCII);
        return MessageDigest.isEqual(tokenBytes, got);
    }

    private void dispatch(String method, String path, Map<String, String> query, String session,
                          InputStream body, long contentLength, OutputStream out) throws Exception {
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
                sendJson(out, 200, resp);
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

            Path target = sc.jobsDir.resolve(id);
            try {
                Files.move(tmp, target, StandardCopyOption.ATOMIC_MOVE);
                tmp = null;
            } catch (FileAlreadyExistsException | DirectoryNotEmptyException | AccessDeniedException exists) {
                // Idempotent retry check: same ID must match exact sha & deadline.
                if (!Files.isDirectory(target)) throw exists;
                String prevSha = Files.readString(target.resolve("sha"), StandardCharsets.UTF_8).trim();
                String prevSec = Files.readString(target.resolve("seconds"), StandardCharsets.UTF_8).trim();
                if (!prevSha.equals(actualSha) || !prevSec.equals(Integer.toString(seconds))) {
                    sendJson(out, 409, Map.of("error", "job id already used for a different request"));
                    return;
                }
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
            case 404: return "Not Found";
            case 409: return "Conflict";
            case 413: return "Payload Too Large";
            default: return "Error";
        }
    }
}
