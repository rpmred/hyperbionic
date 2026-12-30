package dev.hyperbionic.lab;

import android.content.Context;
import android.system.Os;
import android.system.OsConstants;
import java.io.*;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.channels.OverlappingFileLockException;
import java.nio.file.*;
import java.security.*;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.zip.GZIPInputStream;

final class Workspace implements AutoCloseable {
    private final Context app;
    private final Path base;
    private final FileChannel lease;
    private final FileLock lock;
    private final String image, boot;
    private boolean linuxReady;
    // The job records of the workspaces in use, but for the one with a job in it. If that job
    // never comes to its end, the next one finds its record still open and stops.
    private final Map<Path, Journal> journals = new HashMap<>();
    private Journal running;
    static final class Busy extends IOException {
        Busy() { super("workspace busy"); }
    }
    static final class Quarantined extends IOException {
        Quarantined(String detail) { super(detail); }
    }
    private static final long FREE_MARGIN = 64L * 1024 * 1024;
    private final long imageBytes;

    Workspace(Context context, String hash, long bytes) throws Exception {
        this(context, hash, bytes, context);
    }

    Workspace(Context context, String hash, long bytes, Context imageSource) throws Exception {
        app = imageSource;
        image = hash;
        imageBytes = bytes;
        if (!image.matches("[a-f0-9]{64}"))
            throw new IOException("invalid image digest");
        boot = read(Path.of("/proc/sys/kernel/random/boot_id")).trim();
        base = context.getFilesDir().toPath();
        lease = FileChannel.open(
            base.resolve("lease"), StandardOpenOption.WRITE, StandardOpenOption.CREATE);
        try {
            lock = lease.tryLock();
        } catch (OverlappingFileLockException e) {
            lease.close();
            throw new Busy();
        }
        if (lock == null) {
            lease.close();
            throw new Busy();
        }
        Files.createDirectories(base.resolve("direct"));
    }

    static void sync(Path dir) throws Exception {
        FileDescriptor fd = Os.open(dir.toString(), OsConstants.O_RDONLY, 0);
        try {
            Os.fsync(fd);
        } finally {
            Os.close(fd);
        }
    }

    static void write(Path path, String content) throws Exception {
        Path tmp = Files.createTempFile(path.getParent(), "pending-", ".tmp");
        try (FileOutputStream stream = new FileOutputStream(tmp.toFile())) {
            stream.write(content.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            stream.getFD().sync();
        }
        Files.move(tmp, path, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        sync(path.getParent());
    }

    /** Atomic replace without fsync — for non-authoritative heartbeats only. */
    static void writeUnflushed(Path path, String content) throws IOException {
        Path tmp = Files.createTempFile(path.getParent(), "beat-", ".tmp");
        try {
            Files.writeString(tmp, content, java.nio.charset.StandardCharsets.UTF_8);
            Files.move(tmp, path, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            Files.deleteIfExists(tmp);
            throw e;
        }
    }

    static void space(long free, long required) throws IOException {
        if (required < 0 || free - FREE_MARGIN < required)
            throw new IOException("insufficient private storage");
    }

    private void install(Path generation) throws Exception {
        space(base.toFile().getUsableSpace(), imageBytes);
        Path stage = Files.createTempDirectory(base, "stage-");
        Path root = Files.createDirectory(stage.resolve("rootfs"));
        Path log = stage.resolve("install.log");
        ProcessBuilder tar =
            new ProcessBuilder("/system/bin/tar", "-xf", "-", "-C", root.toString());
        tar.redirectErrorStream(true).redirectOutput(log.toFile());
        Process child = tar.start();
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        try (DigestInputStream source =
                 new DigestInputStream(RuntimeService.asset(app, "rootfs.tar.gz"), sha);
            InputStream expanded = new GZIPInputStream(source, 131072);
            OutputStream out = child.getOutputStream()) {
            byte[] buf = new byte[131072];
            for (int n; (n = expanded.read(buf)) != -1;) out.write(buf, 0, n);
        } catch (Exception e) {
            child.destroyForcibly();
            throw new IOException("extract failed " + read(log), e);
        }
        if (!child.waitFor(120, TimeUnit.SECONDS)) {
            child.destroyForcibly();
            throw new IOException("extraction timed out");
        }
        String digest = String.format("%064x", new java.math.BigInteger(1, sha.digest()));
        if (child.exitValue() != 0)
            throw new IOException("extraction failed " + read(log));
        try {
            publish(stage, generation, digest);
        } catch (Exception failed) {
            ProjectStore.deleteTree(stage);
            throw failed;
        }
    }

    void publish(Path stage, Path generation, String digest) throws Exception {
        Path root = stage.resolve("rootfs");
        if (!digest.equals(image) || !Files.isRegularFile(root.resolve("usr/bin/probe")))
            throw new IOException("invalid image " + digest);
        WorkspaceUpgrade.inherit(base, stage, boot);
        Files.createDirectories(stage.resolve("tawcroot"));
        sync(root);
        write(stage.resolve("complete"), image);
        if (Files.exists(generation))
            throw new IOException("generation exists");
        Files.move(stage, generation, StandardCopyOption.ATOMIC_MOVE);
        sync(base);
    }

    static String read(Path file) throws IOException {
        try (InputStream stream = Files.newInputStream(file)) {
            byte[] data = new byte[2048];
            return new String(
                data, 0, Math.max(0, stream.read(data)), java.nio.charset.StandardCharsets.UTF_8);
        }
    }

    Path workspace(boolean linux) throws Exception {
        return workspace(linux, null);
    }

    Path workspace(boolean linux, String claim) throws Exception {
        Path generation = linux ? base.resolve("g-" + image) : base;
        if (!journals.containsKey(generation) && Files.exists(generation)) {
            // Left by versions that marked a job with a file.
            if (Files.exists(generation.resolve("active-job")))
                quarantine(generation, "interrupted " + read(generation.resolve("active-job")));
            journal(generation, claim);
        }
        if (Files.exists(generation.resolve("quarantine")))
            throw new Quarantined("workspace requires inspection after interruption");
        if (linux && !linuxReady) {
            if (!Files.exists(generation))
                install(generation);
            if (!image.equals(read(generation.resolve("complete")))
                || !Files.isDirectory(generation.resolve("rootfs"))
                || !Files.isDirectory(generation.resolve("tawcroot")))
                throw new IOException("incomplete workspace");
            write(base.resolve("active"), generation.getFileName().toString());
            linuxReady = true;
        }
        if (!journals.containsKey(generation))
            journal(generation, claim);
        return generation;
    }

    private static void quarantine(Path dir, String reason) throws Exception {
        write(dir.resolve("quarantine"), reason);
    }

    private void journal(Path dir, String claim) throws Exception {
        Path path = dir.resolve(Journal.NAME);
        if (!Files.exists(path)) {
            Path tmp = Files.createTempFile(dir, "pending-", ".tmp");
            Journal.create(tmp);
            Files.move(tmp, path, StandardCopyOption.ATOMIC_MOVE);
            sync(dir);
        }
        try {
            journals.put(dir, Journal.open(path, boot, claim));
        } catch (Journal.Interrupted e) {
            if (!Files.exists(dir.resolve("quarantine")))
                quarantine(dir, "interrupted " + e.getMessage());
        }
    }

    void begin(Path dir, String id) throws Exception {
        if (running != null)
            running.close();
        if (!journals.containsKey(dir))
            journal(dir, null);
        running = journals.remove(dir);
        if (running == null)
            throw new Quarantined("workspace requires inspection after interruption");
        running.begin(id);
    }
    void finish(Path dir) throws IOException {
        running.finish();
        journals.put(dir, running);
        running = null;
    }
    void end(Path dir, boolean clean) throws Exception {
        if (!clean)
            quarantine(dir, "cleanup uncertain");
        running.end();
        journals.put(dir, running);
        running = null;
    }
    /** Call it once no job has come for a while. The next one then has to wait for storage. */
    void settle() throws IOException {
        for (Journal journal : journals.values()) journal.settle();
    }
    public void close() throws IOException {
        settle();
        for (Journal journal : journals.values()) journal.close();
        if (running != null)
            running.close();
        lock.release();
        lease.close();
    }
}
