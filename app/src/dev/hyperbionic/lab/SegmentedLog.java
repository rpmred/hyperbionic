package dev.hyperbionic.lab;

import java.io.*;
import java.nio.file.*;
import java.util.*;

/**
 * Fixed-size log segments named by absolute byte offset (`log.0`, `log.262144`, ...).
 * Retains the newest four segments (1 MiB window by default). Thread-safe for
 * concurrent live readers and single writer.
 */
final class SegmentedLog {
    static final int DEFAULT_CHUNK = 256 * 1024;
    static final int MAX_SEGMENTS = 4;

    private final Path jobDir;
    private final int chunk;
    private long first;
    private long end;

    SegmentedLog(Path jobDir) throws IOException {
        this(jobDir, DEFAULT_CHUNK);
    }

    SegmentedLog(Path jobDir, int chunk) throws IOException {
        this.jobDir = jobDir;
        this.chunk = chunk;
        long[] segs = listSegments(jobDir);
        if (segs.length > 0) {
            first = segs[0];
            long last = segs[segs.length - 1];
            end = last + Files.size(jobDir.resolve("log." + last));
        }
    }

    synchronized long first() { return first; }
    synchronized long end() { return end; }

    synchronized void write(byte[] data, int off, int len) throws IOException {
        int remaining = len;
        int cursor = off;
        while (remaining > 0) {
            long pos = end % chunk;
            long start = end - pos;
            while (start - first >= (long) MAX_SEGMENTS * chunk) {
                Files.deleteIfExists(jobDir.resolve("log." + first));
                first += chunk;
            }
            int take = (int) Math.min(remaining, chunk - pos);
            Path seg = jobDir.resolve("log." + start);
            try (OutputStream out = Files.newOutputStream(
                     seg, StandardOpenOption.CREATE, StandardOpenOption.APPEND)) {
                out.write(data, cursor, take);
            }
            end += take;
            cursor += take;
            remaining -= take;
        }
    }

    static final class Slice {
        final long start;
        final byte[] data;
        Slice(long start, byte[] data) {
            this.start = start;
            this.data = data;
        }
    }

    static Slice read(Path jobDir, long offset) throws IOException {
        if (offset < 0) throw new IllegalArgumentException("invalid log offset");
        Path legacy = jobDir.resolve("log");
        if (Files.isRegularFile(legacy)) {
            byte[] all = Files.readAllBytes(legacy);
            int from = (int) Math.min(offset, all.length);
            return new Slice(offset, Arrays.copyOfRange(all, from, all.length));
        }
        for (int attempt = 0; attempt < 3; attempt++) {
            long[] segs = listSegments(jobDir);
            if (segs.length == 0) return new Slice(offset, new byte[0]);
            long effectiveStart = Math.max(offset, segs[0]);
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            boolean rotated = false;
            for (long segStart : segs) {
                Path seg = jobDir.resolve("log." + segStart);
                byte[] bytes;
                try {
                    bytes = Files.readAllBytes(seg);
                } catch (NoSuchFileException gone) {
                    rotated = true;
                    break;
                }
                long skip = Math.max(0L, effectiveStart - segStart);
                if (skip < bytes.length) {
                    buf.write(bytes, (int) skip, bytes.length - (int) skip);
                }
            }
            if (!rotated) return new Slice(effectiveStart, buf.toByteArray());
        }
        throw new IOException("log rotated during read");
    }

    private static long[] listSegments(Path jobDir) throws IOException {
        if (!Files.isDirectory(jobDir)) return new long[0];
        List<Long> list = new ArrayList<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(jobDir, "log.*")) {
            for (Path p : ds) {
                String name = p.getFileName().toString();
                if (!name.startsWith("log.")) continue;
                String tail = name.substring(4);
                if (!tail.matches("[0-9]+")) continue;
                list.add(Long.parseLong(tail));
            }
        }
        Collections.sort(list);
        long[] arr = new long[list.size()];
        for (int i = 0; i < arr.length; i++) arr[i] = list.get(i);
        return arr;
    }
}
