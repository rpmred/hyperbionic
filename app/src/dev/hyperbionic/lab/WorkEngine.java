package dev.hyperbionic.lab;

import android.content.Context;
import android.content.ContextWrapper;
import android.os.ParcelFileDescriptor;
import android.os.PowerManager;
import android.os.SystemClock;
import java.io.*;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import org.json.*;

/**
 * Native Android job & workspace supervisor (replaces both Workbench's Worker.java
 * and guest-side controller.py).
 *
 * Key guarantees:
 *  - Runs in the single non-debuggable APK sharing its signed rootfs generation.
 *  - Supervises both HB_LINUX and HB_DIRECT jobs natively without guest Python.
 *  - Caps automatic SIGKILL/OOM retries (default 3) so LMK kills cannot loop forever.
 *  - Writes 5 s heartbeats atomically WITHOUT fsync (durable state lives in CRC32 events + Journal).
 *  - Prunes old project/versions/ directories on import while protecting active revisions.
 *  - Configures live host-assisted guest DNS (DnsProxy) before launching Linux stages.
 */
final class WorkEngine {
    static final String ID_PATTERN = "[A-Za-z0-9_][A-Za-z0-9_-]{0,63}";
    static final int DEFAULT_MAX_KILL_RETRIES = 3;
    static final int MAX_ALLOWED_KILL_RETRIES = 10;
    static final long HEARTBEAT_MS = 5_000L;

    static final class PermanentFailure extends IOException {
        PermanentFailure(String message) { super(message); }
        PermanentFailure(String message, Throwable cause) { super(message, cause); }
    }

    private final Context app;
    private final String session;
    private final boolean recovery;
    private final DnsProxy dnsProxy;
    private final String openUrlEndpoint;
    private final String openUrlToken;
    private final Path base;
    private final ActionLog.DirSync dirSync = dir -> {
        try {
            Workspace.sync(dir);
        } catch (IOException e) {
            throw e;
        } catch (Exception e) {
            throw new IOException("dir sync failed", e);
        }
    };

    private volatile long activeToken;
    volatile boolean pause;
    private final CountDownLatch stopped = new CountDownLatch(1);
    private volatile String activeJobId;

    WorkEngine(Context app, String session, boolean recovery, DnsProxy dnsProxy) {
        this(app, session, recovery, dnsProxy, null, null);
    }

    WorkEngine(Context app, String session, boolean recovery, DnsProxy dnsProxy,
               String openUrlEndpoint, String openUrlToken) {
        if (!session.isEmpty() && (session.length() > 32 || !session.matches(ID_PATTERN)))
            throw new IllegalArgumentException("invalid session");
        this.app = app;
        this.session = session;
        this.recovery = recovery;
        this.dnsProxy = dnsProxy;
        this.openUrlEndpoint = openUrlEndpoint;
        this.openUrlToken = openUrlToken;
        Path root = app.getFilesDir().toPath();
        this.base = session.isEmpty() ? root : root.resolve("s-" + session);
    }

    static final class InteractiveSpec {
        final int route;
        final String[] config;
        final String[] argv;
        final String[] env;
        InteractiveSpec(int route, String[] config, String[] argv, String[] env) {
            this.route = route;
            this.config = config;
            this.argv = argv;
            this.env = env;
        }
    }

    static final class InteractiveSession implements AutoCloseable {
        final Workspace lease;
        final InteractiveSpec spec;
        InteractiveSession(Workspace lease, InteractiveSpec spec) {
            this.lease = lease;
            this.spec = spec;
        }
        @Override public void close() throws IOException {
            lease.close();
        }
    }

    InteractiveSession openInteractive(String projectName, boolean direct,
                                       List<String> argv, String term) throws Exception {
        String cleanProject = ProjectStore.checkName(projectName);
        if (argv == null || argv.isEmpty() || argv.size() > 120)
            throw new IllegalArgumentException("invalid argv");
        for (int i = 0; i < argv.size(); i++) {
            String a = argv.get(i);
            if (a == null || a.indexOf('\0') >= 0 || (i == 0 && a.isEmpty()))
                throw new IllegalArgumentException("invalid argv element");
        }
        JSONObject manifest = RuntimeService.load(app);
        String image = manifest.getString("image");
        Files.createDirectories(base);
        Workspace lease = new Workspace(storageContext(), image, manifest.getLong("size"));
        try {
            Path gen = lease.workspace(!direct);
            Path rootfs = (direct ? base.resolve("g-" + image) : gen).resolve("rootfs");
            if (!direct && dnsProxy != null) {
                dnsProxy.configure(rootfs);
            }
            Path projectDir = rootfs.resolve("work/spaces").resolve(cleanProject);
            Path build = Files.createDirectories(projectDir.resolve("build"));
            Path home = Files.createDirectories(projectDir.resolve("home"));
            if (!direct) ProjectDefaults.seed(rootfs, home);
            String guestSrc = "/work/spaces/" + cleanProject;
            Path currentSrc = projectDir.resolve("current/src");
            if (Files.isDirectory(currentSrc)) {
                guestSrc = "/work/spaces/" + cleanProject + "/current/src";
            }
            String guestBuild = "/work/spaces/" + cleanProject + "/build";
            String guestHome = "/work/spaces/" + cleanProject + "/home";
            String[] baseEnv = direct ? loadDirectEnv(manifest, base) : loadGuestEnv(manifest);
            String[] execArgv = buildExecArgv(direct, guestSrc, argv);
            String[] execEnv = buildExecEnv(
                baseEnv,
                direct,
                direct ? home.toString() : guestHome,
                direct ? build.toString() : guestBuild,
                "pty",
                openUrlEndpoint,
                openUrlToken,
                term != null && !term.isEmpty() ? term : "xterm-256color");
            String[] config = {
                app.getApplicationInfo().nativeLibraryDir,
                direct ? base.toString() : gen.toString()
            };
            return new InteractiveSession(lease, new InteractiveSpec(direct ? 1 : 2, config, execArgv, execEnv));
        } catch (Exception e) {
            try { lease.close(); } catch (IOException ignored) {}
            throw e;
        }
    }

    Path baseDir() { return base; }
    String activeJobId() { return activeJobId; }

    void interruptActive() {
        long t = activeToken;
        if (t != 0) RuntimeService.interrupt(t);
    }

    void interruptJob(String id) {
        if (id != null && id.equals(activeJobId)) interruptActive();
    }

    boolean awaitStopped(long timeoutMs) {
        try {
            return stopped.await(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    static Path resolveJobsDir(Context app, String session, String image) {
        Path root = app.getFilesDir().toPath();
        Path b = session.isEmpty() ? root : root.resolve("s-" + session);
        return b.resolve("g-" + image).resolve("rootfs/work/.jobs");
    }

    static Path resolveGeneration(Context app, String session, String image) {
        Path root = app.getFilesDir().toPath();
        Path b = session.isEmpty() ? root : root.resolve("s-" + session);
        return b.resolve("g-" + image);
    }

    private Context storageContext() {
        return new ContextWrapper(app) {
            @Override public File getFilesDir() { return base.toFile(); }
        };
    }

    private String[] loadGuestEnv(JSONObject manifest) throws Exception {
        JSONArray vars = manifest.getJSONObject("jobs").getJSONObject("linux.setup").getJSONArray("env");
        String[] result = new String[vars.length()];
        for (int i = 0; i < vars.length(); i++) result[i] = vars.getString(i);
        return result;
    }

    private String[] loadDirectEnv(JSONObject manifest, Path gen) throws Exception {
        JSONArray vars = manifest.getJSONObject("jobs").getJSONObject("direct.read").getJSONArray("env");
        String libs = app.getApplicationInfo().nativeLibraryDir;
        String dir = gen.toString();
        String[] result = new String[vars.length()];
        for (int i = 0; i < vars.length(); i++)
            result[i] = vars.getString(i).replace("@LIB@", libs).replace("@DATA@", dir);
        return result;
    }

    private String claim(Path job) throws Exception {
        Path shaPath = job.resolve("sha");
        if (!Files.isRegularFile(shaPath))
            throw new PermanentFailure("missing sha for job " + job.getFileName());
        String digest = Workspace.read(shaPath).trim();
        if (!digest.matches("[a-f0-9]{64}"))
            throw new PermanentFailure("invalid digest");
        return "work:" + job.getFileName() + ":" + digest;
    }

    private long spent(Path job, JSONObject row) throws IOException {
        int attempt = row.optInt("attempt");
        if (attempt == 0) return 0;
        long used = Math.max(1000L, row.optLong("attemptRuntimeMs"));
        Path progress = job.resolve("progress");
        if (Files.exists(progress)) {
            try {
                JSONObject beat = new JSONObject(Files.readString(progress));
                if (beat.optInt("attempt") == attempt)
                    used = Math.max(used, beat.optLong("attemptElapsedMs"));
            } catch (JSONException | java.nio.charset.CharacterCodingException ignored) {
                // Non-authoritative heartbeat; durable checkpoints live in events.
            }
        }
        return row.optLong("priorMs") + used;
    }

    /** Ensure the rootfs generation is extracted, DNS is configured, and .jobs exists. */
    String prepareWorkspace() throws Exception {
        JSONObject manifest = RuntimeService.load(app);
        String image = manifest.getString("image");
        Files.createDirectories(base);
        try (Workspace w = new Workspace(storageContext(), image, manifest.getLong("size"))) {
            Path expected = base.resolve("g-" + image);
            Path owner = expected.resolve("claim");
            String key = Files.exists(owner) ? Workspace.read(owner).trim() : null;
            Path gen = w.workspace(true, key);
            if (dnsProxy != null) dnsProxy.configure(gen.resolve("rootfs"));
            Files.createDirectories(gen.resolve("rootfs/work/.jobs/.pending"));
            Files.createDirectories(gen.resolve("rootfs/work/spaces"));
        }
        return image;
    }

    /** Drain all pending/in-flight jobs once (returns when queue is empty or paused). */
    void drainOnce() throws Exception {
        try {
            JSONObject manifest = RuntimeService.load(app);
            String image = manifest.getString("image");
            String[] guestEnv = loadGuestEnv(manifest);
            Files.createDirectories(base);
            try (Workspace w = new Workspace(storageContext(), image, manifest.getLong("size"))) {
                if (recovery) {
                    Path sched = base.resolve("scheduled");
                    if (!Files.exists(sched) || !image.equals(Workspace.read(sched).trim()))
                        return;
                }
                Path expected = base.resolve("g-" + image);
                Path jobs = expected.resolve("rootfs/work/.jobs");
                Path owner = expected.resolve("claim");
                String key = Files.exists(owner) ? Workspace.read(owner).trim() : null;
                Path first = null;
                if (key != null && !key.isEmpty()) {
                    String[] parts = key.split(":");
                    if (parts.length != 3 || !parts[1].matches(ID_PATTERN))
                        throw new PermanentFailure("invalid owner claim");
                    first = jobs.resolve(parts[1]);
                    if (!key.equals(claim(first)))
                        throw new PermanentFailure("request changed under active claim");
                }
                Path gen;
                try {
                    gen = w.workspace(true, key);
                } catch (Workspace.Quarantined q) {
                    throw new PermanentFailure(q.getMessage(), q);
                }
                String[] directEnv = loadDirectEnv(manifest, base);
                if (dnsProxy != null) dnsProxy.configure(gen.resolve("rootfs"));
                Files.createDirectories(jobs);
                Path pending = Files.createDirectories(jobs.resolve(".pending"));
                Files.createDirectories(gen.resolve("rootfs/work/spaces"));
                if (!recovery) {
                    RecoveryService.arm(app, session, false);
                    Workspace.write(base.resolve("scheduled"), image);
                }
                Workspace.writeUnflushed(base.resolve("worker"),
                    (recovery ? "recovering " : "ready ") + android.os.Process.myPid());

                while (!pause) {
                    File[] queue = jobs.toFile().listFiles(file ->
                        file.isDirectory() && file.getName().matches(ID_PATTERN)
                        && (new File(file, "ready").exists()
                            || Files.exists(pending.resolve(file.getName()))));
                    if (queue == null) throw new IOException("cannot read queue");
                    Arrays.sort(queue, Comparator.comparingLong(File::lastModified)
                                                 .thenComparing(File::getName));
                    Path next = first != null ? first : queue.length == 0 ? null : queue[0].toPath();
                    first = null;
                    if (next == null) break;
                    boolean done = runJob(w, gen, jobs, owner, next, guestEnv, directEnv);
                    if (!done) {
                        first = next;
                        continue;
                    }
                    Files.deleteIfExists(next.resolve("ready"));
                    Files.deleteIfExists(pending.resolve(next.getFileName()));
                    Files.deleteIfExists(owner);
                }
            }
        } finally {
            activeJobId = null;
            stopped.countDown();
        }
    }

    private boolean runJob(Workspace w, Path gen, Path jobs, Path owner, Path job,
                           String[] guestEnv, String[] directEnv) throws Exception {
        String id = job.getFileName().toString();
        activeJobId = id;
        Path state = job.resolve("status");
        int seconds;
        try {
            seconds = Integer.parseInt(Workspace.read(job.resolve("seconds")).trim());
        } catch (Exception e) {
            throw new PermanentFailure("invalid deadline", e);
        }
        if (seconds < 1 || seconds > 86400) throw new PermanentFailure("invalid deadline");
        PowerManager power = app.getSystemService(PowerManager.class);
        long now = System.currentTimeMillis();
        JSONObject row;
        if (Files.exists(state)) {
            row = new JSONObject(Files.readString(state));
            if (!"running".equals(row.getString("state"))) {
                if (Files.exists(owner)) {
                    w.begin(gen, claim(job));
                    w.finish(gen);
                }
                return true;
            }
            if (!row.optBoolean("recovery") || !Files.exists(owner)
                || row.optInt("timeoutSeconds") != seconds)
                throw new PermanentFailure("unrecognized claim");
        } else {
            for (String file : new String[] {"request.zip", "sha", "seconds"}) {
                try (FileChannel ch = FileChannel.open(job.resolve(file), StandardOpenOption.WRITE)) {
                    ch.force(true);
                }
            }
            Workspace.sync(job);
            Workspace.sync(jobs);
            row = new JSONObject()
                .put("id", id)
                .put("state", "running")
                .put("thermalStart", power.getCurrentThermalStatus())
                .put("recovery", true)
                .put("startedMs", now)
                .put("timeoutSeconds", seconds)
                .put("killRetries", 0)
                .put("image", gen.getFileName().toString().substring(2));
        }

        long prior = spent(job, row);
        long left = seconds * 1000L - prior;
        boolean cancel = Files.exists(job.resolve("cancel"));
        String key = claim(job);
        Workspace.write(owner, key);
        w.begin(gen, key);
        if (cancel || left <= 0) {
            row.put("state", cancel ? "cancelled" : "timeout").put("finishedMs", now);
        } else {
            row.remove("attemptRuntimeMs");
            row.put("priorMs", prior)
               .put("attempt", row.optInt("attempt") + 1)
               .put("attemptMs", now)
               .put("workerPid", android.os.Process.myPid());
            Workspace.write(state, row.toString());
            if (!recovery) {
                try {
                    RecoveryService.arm(app, session, true);
                } catch (IOException | IllegalStateException unavailable) {
                    android.util.Log.w("Hyperbionic", "early check unavailable", unavailable);
                }
            }
            JSONObject result = new JSONObject(row.toString());
            int maxKillRetries = executeJob(w, gen, jobs, job, result, prior, left, power, guestEnv, directEnv);
            boolean killed = "killed".equals(result.optString("state"));
            boolean preempted = pause && "cancelled".equals(result.optString("state"))
                && !Files.exists(job.resolve("cancel"));
            if (killed) {
                int retries = row.optInt("killRetries", 0) + 1;
                row.put("killRetries", retries);
                row.put("attemptRuntimeMs", result.optLong("ns") / 1_000_000L);
                if (retries > maxKillRetries) {
                    result.put("state", "failed")
                          .put("killRetries", retries)
                          .put("reason", "killed_limit_exceeded");
                    row = result;
                } else {
                    Workspace.write(state, row.toString());
                    w.finish(gen);
                    SystemClock.sleep(1000L << Math.min(3, retries - 1));
                    return false;
                }
            } else if (preempted) {
                row.put("attemptRuntimeMs", result.optLong("ns") / 1_000_000L);
                Workspace.write(state, row.toString());
                w.finish(gen);
                return false;
            } else {
                row = result;
            }
        }
        Workspace.write(state, row.toString());
        w.finish(gen);
        return true;
    }

    private Set<String> collectProtectedRevisions(Path jobsDir) {
        Set<String> keep = new HashSet<>();
        File[] all = jobsDir.toFile().listFiles(File::isDirectory);
        if (all == null) return keep;
        for (File dir : all) {
            Path status = dir.toPath().resolve("status");
            Path rev = dir.toPath().resolve("revision");
            if (!Files.isRegularFile(rev)) continue;
            try {
                boolean active = !Files.isRegularFile(status)
                    || "running".equals(new JSONObject(Files.readString(status)).optString("state"));
                if (active) keep.add(Files.readString(rev).trim());
            } catch (Exception ignored) {
            }
        }
        return keep;
    }

    private int executeJob(Workspace w, Path gen, Path jobsDir, Path job, JSONObject row,
                           long priorMs, long remainingMs, PowerManager power,
                           String[] guestEnv, String[] directEnv) throws Exception {
        long startNs = SystemClock.elapsedRealtimeNanos();
        Path payload = job.resolve("request.zip");
        String expectedSha = Workspace.read(job.resolve("sha")).trim();
        String actualSha = ProjectStore.sha256(payload);
        if (!actualSha.equals(expectedSha))
            throw new PermanentFailure("transfer hash mismatch");

        JSONObject request;
        try (ZipFile zip = new ZipFile(payload.toFile())) {
            ZipEntry entry = zip.getEntry("request.json");
            if (entry == null) throw new PermanentFailure("missing request.json");
            try (InputStream in = zip.getInputStream(entry)) {
                request = new JSONObject(new String(in.readAllBytes(), StandardCharsets.UTF_8));
            }
        }

        String action = request.getString("action");
        String projectName = ProjectStore.checkName(request.getString("project"));
        int maxKillRetries = request.optInt("maxKillRetries", DEFAULT_MAX_KILL_RETRIES);
        if (maxKillRetries < 0 || maxKillRetries > MAX_ALLOWED_KILL_RETRIES)
            throw new PermanentFailure("invalid maxKillRetries");

        Path rootfs = gen.resolve("rootfs");
        Path projectDir = rootfs.resolve("work/spaces").resolve(projectName);
        Files.createDirectories(projectDir);

        if ("import".equals(action)) {
            Set<String> protectedRevs = collectProtectedRevisions(jobsDir);
            ProjectStore.importArchive(payload, projectDir, actualSha, protectedRevs, dirSync);
            finishRow(row, "done", 0, 0, 0, 0, startNs, power, actualSha + "\n", "");
            return maxKillRetries;
        }

        boolean adHocExec = "exec".equals(action);
        Path build = Files.createDirectories(projectDir.resolve("build"));
        Path home = Files.createDirectories(projectDir.resolve("home"));
        ProjectDefaults.seed(rootfs, home);
        String sourceRev;
        if (adHocExec) {
            sourceRev = "exec";
        } else {
            Path current = projectDir.resolve("current").toRealPath();
            sourceRev = Files.readString(current.resolve("revision"), StandardCharsets.UTF_8).trim();
            Path revFile = job.resolve("revision");
            int attempt = row.getInt("attempt");
            if (attempt > 1 && Files.isRegularFile(revFile)) {
                String prev = Files.readString(revFile, StandardCharsets.UTF_8).trim();
                if (!prev.equals(sourceRev))
                    throw new PermanentFailure("source revision changed");
            }
            Workspace.write(revFile, sourceRev);
        }

        if ("export".equals(action)) {
            String file = request.getString("file");
            String hash = ProjectStore.exportArtifact(projectDir, file, job.resolve("artifact"));
            finishRow(row, "done", 0, 0, 0, 0, startNs, power, hash + "\n", "");
            return maxKillRetries;
        }

        if (!"run".equals(action) && !"plan".equals(action) && !adHocExec)
            throw new PermanentFailure("invalid request action: " + action);

        int attempt = row.getInt("attempt");

        List<StageSpec> plan = parseStages(request);
        boolean direct = "direct".equals(request.optString("route", "linux"));

        Path streamFile = job.resolve("stream");
        String streamKey;
        if (!Files.isRegularFile(streamFile)) {
            byte[] rand = new byte[16];
            new SecureRandom().nextBytes(rand);
            streamKey = ProjectStore.hex(rand);
            Workspace.write(streamFile, streamKey);
        } else {
            streamKey = Files.readString(streamFile, StandardCharsets.UTF_8).trim();
        }
        if (!streamKey.matches("[0-9a-f]{32}"))
            throw new PermanentFailure("invalid stream identity");

        ActionLog log = new ActionLog(job, streamKey, dirSync);
        ActionLog.Actions actions = new ActionLog.Actions(log);
        // Align cumulative elapsed time across killed attempts with Worker's priorMs.
        actions.raiseElapsed(priorMs);

        Map<String, Object> identity = new LinkedHashMap<>();
        identity.put("project", projectName);
        identity.put("request", actualSha);
        identity.put("revision", sourceRev);
        identity.put("stages", (long) plan.size());

        Map<String, Object> info = new LinkedHashMap<>();
        info.put("attempt", (long) attempt);
        info.put("request", actualSha);
        info.put("project", projectName);
        info.put("stages", (long) plan.size());
        info.put("completed", 0L);
        info.put("revision", sourceRev);

        int completed = 0;
        for (int idx = 1; idx <= actions.results().size(); idx++) {
            Map<String, Object> ev = actions.results().get(idx - 1);
            for (Map.Entry<String, Object> idEnt : identity.entrySet()) {
                if (!Objects.equals(ev.get(idEnt.getKey()), idEnt.getValue()))
                    throw new PermanentFailure("checkpoint identity changed");
            }
            if (idx > plan.size()
                || CanonicalJson.asInt(ev.get("index"), "index") != idx
                || !plan.get(idx - 1).name.equals(ev.get("stage"))
                || (ev.containsKey("v") && !actionId(streamKey, identity, idx).equals(ev.get("actionId")))) {
                throw new PermanentFailure("invalid checkpoint order");
            }
            int prevExit = CanonicalJson.asInt(ev.get("exit"), "exit");
            if (prevExit != 0) {
                int code = prevExit > 0 ? prevExit : 128 - prevExit;
                finishRow(row, "failed", 0, code, 0, 0, startNs, power, "", "");
                return maxKillRetries;
            }
            completed = idx;
            info.put("completed", (long) idx);
            info.put("stage", ev.get("stage"));
            info.put("index", (long) idx);
            info.put("pid", null);
        }
        if (actions.pending() != null
            && !actionId(streamKey, identity, completed + 1).equals(actions.pending().get("actionId"))) {
            throw new PermanentFailure("pending action identity changed");
        }

        SegmentedLog output = new SegmentedLog(job);
        long attemptStartMs = SystemClock.elapsedRealtime();

        String guestSrc = adHocExec ? "/work" : "/work/spaces/" + projectName + "/current/src";
        String guestBuild = "/work/spaces/" + projectName + "/build";
        String guestHome = "/work/spaces/" + projectName + "/home";

        for (int index = 1; index <= plan.size(); index++) {
            if (index <= completed) continue;
            StageSpec step = plan.get(index - 1);
            info.put("stage", step.name);
            info.put("index", (long) index);
            info.put("pid", null);
            if (pause || Files.exists(job.resolve("cancel"))) {
                finishRow(row, "cancelled", 0, 130, 0, 0, startNs, power, "", "");
                return maxKillRetries;
            }

            long activeMs = SystemClock.elapsedRealtime() - attemptStartMs;
            long stageLeft = remainingMs - activeMs;
            if (stageLeft <= 0) {
                finishRow(row, "timeout", 0, -1, 9, 0, startNs, power, "", "");
                return maxKillRetries;
            }

            updateInfo(info, actions.elapsed(), activeMs, output);
            String actId = actionId(streamKey, identity, index);
            info.put("actionId", actId);

            Map<String, Object> intentFields = new LinkedHashMap<>();
            intentFields.put("index", (long) index);
            intentFields.put("stage", step.name);
            intentFields.put("elapsedMs", info.get("elapsedMs"));
            boolean mayRepeat = actions.begin(actId, attempt, intentFields);
            info.put("mayRepeatEffects", mayRepeat);
            publishHeartbeat(job, info);

            if (pause || Files.exists(job.resolve("cancel"))) {
                finishRow(row, "cancelled", 0, 130, 0, 0, startNs, power, "", "");
                return maxKillRetries;
            }

            int route = direct ? 1 : 2;
            String[] execArgv = buildExecArgv(direct, guestSrc, step.argv);
            String[] execEnv = buildExecEnv(direct ? directEnv : guestEnv,
                direct,
                direct ? home.toString() : guestHome,
                direct ? build.toString() : guestBuild,
                actId,
                openUrlEndpoint,
                openUrlToken,
                null);
            String[] config = {
                app.getApplicationInfo().nativeLibraryDir,
                direct ? base.toString() : gen.toString()
            };

            ParcelFileDescriptor[] pipe = ParcelFileDescriptor.createPipe();
            int writeFd = pipe[1].detachFd();
            int[] status = new int[5];
            long token = SystemClock.elapsedRealtimeNanos();
            activeToken = token;

            Thread reader = new Thread(() -> {
                byte[] buf = new byte[16384];
                try (InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(pipe[0])) {
                    for (int n; (n = in.read(buf)) != -1;) {
                        output.write(buf, 0, n);
                    }
                } catch (IOException ignored) {
                }
            }, "hb-log-" + job.getFileName());
            reader.setDaemon(true);
            reader.start();

            ScheduledExecutorService hb = Executors.newSingleThreadScheduledExecutor();
            int rc;
            try {
                hb.scheduleWithFixedDelay(() -> {
                    if (pause || Files.exists(job.resolve("cancel"))) {
                        RuntimeService.interrupt(token);
                    }
                    long nowActive = SystemClock.elapsedRealtime() - attemptStartMs;
                    synchronized (info) {
                        updateInfo(info, actions.elapsed(), nowActive, output);
                        publishHeartbeat(job, info);
                    }
                }, 100, HEARTBEAT_MS, TimeUnit.MILLISECONDS);
                int deadline = (int) Math.min(Integer.MAX_VALUE, Math.max(1L, stageLeft));
                rc = RuntimeService.executeStream(token, route, config, execArgv, execEnv, deadline, writeFd, status);
            } finally {
                activeToken = 0;
                hb.shutdownNow();
                try { reader.join(5000); } catch (InterruptedException ignored) { Thread.currentThread().interrupt(); }
            }

            int exitCode = status[0];
            int sig = status[1];
            int cancelled = status[2];
            int timedOut = status[3];
            int cleanupErr = status[4];

            if (cleanupErr != 0) {
                w.end(gen, false);
                finishRow(row, "error", rc, exitCode, sig, cleanupErr, startNs, power, "", "cleanup uncertain");
                Workspace.write(job.resolve("status"), row.toString());
                throw new IOException("cleanup uncertain");
            }
            if (rc != 0) {
                finishRow(row, "error", rc, exitCode, sig, 0, startNs, power, "", "launch failed: " + rc);
                return maxKillRetries;
            }
            if (cancelled != 0) {
                finishRow(row, "cancelled", 0, exitCode, sig, 0, startNs, power, "", "");
                return maxKillRetries;
            }
            if (timedOut != 0) {
                finishRow(row, "timeout", 0, exitCode, sig, 0, startNs, power, "", "");
                return maxKillRetries;
            }
            if (sig == 9) {
                // External or LMK SIGKILL — do NOT commit terminal failure yet; caller enforces kill retry cap.
                finishRow(row, "killed", 0, 137, 9, 0, startNs, power, "", "");
                return maxKillRetries;
            }

            int stageRc = sig != 0 ? -sig : exitCode;
            if (stageRc == 0) completed = index;
            long nowActive = SystemClock.elapsedRealtime() - attemptStartMs;
            synchronized (info) {
                info.put("completed", (long) completed);
                info.put("pid", null);
                updateInfo(info, actions.elapsed(), nowActive, output);
                actions.finish(stageRc, info);
                publishHeartbeat(job, info);
            }
            if (stageRc != 0) {
                int code = stageRc > 0 ? stageRc : 128 - stageRc;
                finishRow(row, "failed", 0, code, sig, 0, startNs, power, "", "");
                return maxKillRetries;
            }
        }

        if (!info.containsKey("actionId")) {
            long nowActive = SystemClock.elapsedRealtime() - attemptStartMs;
            updateInfo(info, actions.elapsed(), nowActive, output);
            publishHeartbeat(job, info);
        }
        String summary = CanonicalJson.encode(Map.of(
            "bytes", output.end(),
            "truncated", output.first() > 0));
        finishRow(row, "done", 0, 0, 0, 0, startNs, power, summary + "\n", "");
        return maxKillRetries;
    }

    private static void finishRow(JSONObject row, String state, int error, int exit, int signal,
                                  int cleanup, long startNs, PowerManager power,
                                  String stdout, String stderr) throws Exception {
        row.put("finishedMs", System.currentTimeMillis())
           .put("state", state)
           .put("ns", SystemClock.elapsedRealtimeNanos() - startNs)
           .put("thermalEnd", power.getCurrentThermalStatus())
           .put("error", error)
           .put("exit", exit)
           .put("signal", signal)
           .put("cleanup", cleanup)
           .put("stdout", stdout)
           .put("stderr", stderr);
    }

    private static void updateInfo(Map<String, Object> info, long elapsedBase,
                                   long activeMs, SegmentedLog output) {
        info.put("attemptElapsedMs", activeMs);
        info.put("elapsedMs", elapsedBase + activeMs);
        info.put("heartbeatMs", System.currentTimeMillis());
        info.put("logStart", output.first());
        info.put("logEnd", output.end());
    }

    private static void publishHeartbeat(Path job, Map<String, Object> info) {
        try {
            // Unflushed atomic rename: avoids 5-second flash fsync storms for non-authoritative progress.
            Workspace.writeUnflushed(job.resolve("progress"), CanonicalJson.encode(info));
        } catch (IOException ignored) {
        }
    }

    private static String actionId(String stream, Map<String, Object> identity, int index) throws Exception {
        byte[] data = CanonicalJson.encodeBytes(List.of(stream, identity, (long) index));
        return ProjectStore.sha256Bytes(data);
    }

    private static String[] buildExecArgv(boolean direct, String guestSrc, List<String> stageArgv)
            throws PermanentFailure {
        if (direct) {
            if (stageArgv.size() > 120) throw new PermanentFailure("too many arguments");
            return stageArgv.toArray(new String[0]);
        }
        if (stageArgv.size() > 120) throw new PermanentFailure("too many arguments");
        String[] out = new String[stageArgv.size() + 5];
        out[0] = "/bin/sh";
        out[1] = "-c";
        out[2] = "cd \"$1\" && shift && exec \"$@\"";
        out[3] = "hb";
        out[4] = guestSrc;
        for (int i = 0; i < stageArgv.size(); i++) out[5 + i] = stageArgv.get(i);
        return out;
    }

    static String[] buildExecEnv(String[] baseEnv, boolean direct, String home, String build,
                                 String actionId, String openUrlEndpoint,
                                 String openUrlToken, String termOverride) {
        Map<String, String> map = new LinkedHashMap<>();
        for (String entry : baseEnv) {
            int eq = entry.indexOf('=');
            if (eq > 0) map.put(entry.substring(0, eq), entry.substring(eq + 1));
        }
        if (!direct) {
            if ("off".equals(map.get("GOPROXY"))) {
                map.put("GOPROXY", "https://proxy.golang.org,direct");
            }
            if ("2".equals(map.get("GOMAXPROCS"))) {
                map.remove("GOMAXPROCS");
            }
            if ("C".equals(map.get("LANG"))) {
                map.put("LANG", "C.UTF-8");
            }
            if ("C".equals(map.get("LC_ALL"))) {
                map.put("LC_ALL", "C.UTF-8");
            }
            map.putIfAbsent("USER", "root");
            map.putIfAbsent("LOGNAME", "root");
            map.putIfAbsent("SHELL", "/bin/sh");
        }
        String basePath = map.getOrDefault("PATH", "/opt/node/bin:/opt/go/bin:/opt/python/bin:/usr/bin:/bin");
        if (!basePath.startsWith(home + "/.local/bin:")) {
            map.put("PATH", home + "/.local/bin:" + home + "/.cargo/bin:" + basePath);
        }
        if (termOverride != null && !termOverride.isEmpty()) {
            map.put("TERM", termOverride);
        }
        map.put("HOME", home);
        map.put("HB_BUILD", build);
        map.put("GOCACHE", home + "/go-cache");
        map.put("CARGO_HOME", home + "/.cargo");
        map.put("SSL_CERT_FILE", "/etc/ssl/certs/ca-certificates.crt");
        map.put("CURL_CA_BUNDLE", "/etc/ssl/certs/ca-certificates.crt");
        map.put("HB_ACTION_ID", actionId);
        if (openUrlEndpoint != null && openUrlToken != null) {
            map.put("BROWSER", "/usr/bin/xdg-open");
            map.put("HB_OPEN_URL_ENDPOINT", openUrlEndpoint);
            map.put("HB_OPEN_URL_TOKEN", openUrlToken);
        }
        String[] out = new String[map.size()];
        int i = 0;
        for (Map.Entry<String, String> e : map.entrySet())
            out[i++] = e.getKey() + "=" + e.getValue();
        return out;
    }

    private static final class StageSpec {
        final String name;
        final List<String> argv;
        StageSpec(String name, List<String> argv) {
            this.name = name;
            this.argv = argv;
        }
    }

    private static List<StageSpec> parseStages(JSONObject request) throws Exception {
        List<StageSpec> result = new ArrayList<>();
        if ("run".equals(request.getString("action")) || "exec".equals(request.getString("action"))) {
            JSONArray raw = request.getJSONArray("argv");
            result.add(new StageSpec("run", parseArgv(raw)));
        } else {
            JSONArray steps = request.getJSONArray("stages");
            if (steps.length() < 1 || steps.length() > 256)
                throw new PermanentFailure("expected 1 to 256 stages");
            Set<String> seen = new HashSet<>();
            for (int i = 0; i < steps.length(); i++) {
                JSONObject s = steps.getJSONObject(i);
                String name = ProjectStore.checkName(s.getString("name"));
                if (!seen.add(name)) throw new PermanentFailure("duplicate stage: " + name);
                result.add(new StageSpec(name, parseArgv(s.getJSONArray("argv"))));
            }
        }
        return result;
    }

    private static List<String> parseArgv(JSONArray raw) throws Exception {
        if (raw.length() == 0) throw new PermanentFailure("empty argv");
        List<String> args = new ArrayList<>(raw.length());
        for (int i = 0; i < raw.length(); i++) {
            String a = raw.getString(i);
            if (a.indexOf('\0') >= 0) throw new PermanentFailure("NUL in argument");
            if (i == 0 && a.isEmpty()) throw new PermanentFailure("empty executable");
            args.add(a);
        }
        return args;
    }
}
