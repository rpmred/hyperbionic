package dev.hyperbionic.lab;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.CRC32;

/**
 * Durable CRC32-checked append-only ordered action log (native Java replacement
 * for controller.py's LocalLog + Actions). Zero Android dependencies.
 */
final class ActionLog {
    @FunctionalInterface
    interface DirSync {
        void sync(Path dir) throws IOException;
    }

    private final Path path;
    private final String stream;
    private final DirSync dirSync;
    private long position = -1;
    private long byteOffset = -1;

    ActionLog(Path jobDir, String stream, DirSync dirSync) {
        this.path = jobDir.resolve("events");
        this.stream = stream;
        this.dirSync = dirSync;
    }

    String stream() { return stream; }

    static long crc32(byte[] data) {
        CRC32 crc = new CRC32();
        crc.update(data);
        return crc.getValue();
    }

    List<Map<String, Object>> poll(long start) throws IOException {
        if (start < 0) throw new IllegalArgumentException("invalid cursor");
        List<Map<String, Object>> rows = new ArrayList<>();
        try (FileChannel ch = FileChannel.open(path,
                StandardOpenOption.CREATE, StandardOpenOption.READ, StandardOpenOption.WRITE);
             FileLock ignored = ch.lock()) {
            long size = ch.size();
            byte[] all = new byte[(int) size];
            ByteBuffer bb = ByteBuffer.wrap(all);
            while (bb.hasRemaining()) {
                if (ch.read(bb) <= 0) break;
            }
            int lineStart = 0;
            long pos = 0;
            boolean modern = false;
            int validLen = all.length;
            while (lineStart < all.length) {
                int nl = -1;
                for (int i = lineStart; i < all.length; i++) {
                    if (all[i] == '\n') { nl = i; break; }
                }
                if (nl < 0) {
                    // Truncate torn incomplete line so no launch follows an incomplete intent.
                    ch.truncate(lineStart);
                    ch.force(true);
                    validLen = lineStart;
                    break;
                }
                String line = new String(all, lineStart, nl - lineStart, StandardCharsets.UTF_8);
                Map<String, Object> row = CanonicalJson.parseObject(line);
                if (row.containsKey("v")) {
                    modern = true;
                    Object rawCrc = row.remove("crc32");
                    long expectedCrc = CanonicalJson.asLong(rawCrc, "crc32");
                    long v = CanonicalJson.asLong(row.get("v"), "v");
                    long p = CanonicalJson.asLong(row.get("position"), "position");
                    String st = CanonicalJson.asString(row.get("stream"), "stream");
                    if (v != 1L || p != pos || !stream.equals(st)
                        || crc32(CanonicalJson.encodeBytes(row)) != expectedCrc) {
                        throw new IllegalArgumentException("invalid action record");
                    }
                } else if (modern || row.containsKey("position") || row.containsKey("crc32")) {
                    throw new IllegalArgumentException("unexpected legacy record");
                }
                if (pos >= start) rows.add(row);
                pos++;
                lineStart = nl + 1;
            }
            if (start > pos) throw new IllegalArgumentException("missing log position");
            byteOffset = validLen;
            position = pos;
        }
        return rows;
    }

    private long append(long expected, String event, Map<String, Object> fields) throws IOException {
        try (FileChannel ch = FileChannel.open(path,
                StandardOpenOption.CREATE, StandardOpenOption.WRITE, StandardOpenOption.APPEND);
             FileLock ignored = ch.lock()) {
            if (position < 0 || expected != position || ch.size() != byteOffset) {
                throw new IllegalStateException("stale action log cursor");
            }
            Map<String, Object> row = new LinkedHashMap<>(fields);
            row.put("v", 1L);
            row.put("stream", stream);
            row.put("position", expected);
            row.put("event", event);
            long sum = crc32(CanonicalJson.encodeBytes(row));
            row.put("crc32", sum);
            byte[] encoded = (CanonicalJson.encode(row) + "\n").getBytes(StandardCharsets.UTF_8);
            ByteBuffer bb = ByteBuffer.wrap(encoded);
            while (bb.hasRemaining()) ch.write(bb);
            ch.force(false);
            if (byteOffset == 0 && dirSync != null) {
                dirSync.sync(path.getParent());
            }
            byteOffset += encoded.length;
            position++;
            return expected;
        }
    }

    long commitIntent(long expected, Map<String, Object> fields) throws IOException {
        return append(expected, "intent", fields);
    }

    long appendResult(long expected, Map<String, Object> fields) throws IOException {
        return append(expected, "result", fields);
    }

    /** Read complete verified NDJSON lines at or after zero-based `start`. */
    static byte[] readVerifiedLines(Path jobDir, long start) throws IOException {
        if (start < 0) throw new IllegalArgumentException("invalid event position");
        Path events = jobDir.resolve("events");
        if (!Files.isRegularFile(events)) return new byte[0];
        byte[] raw = Files.readAllBytes(events);
        int lastNl = -1;
        for (int i = raw.length - 1; i >= 0; i--) {
            if (raw[i] == '\n') { lastNl = i; break; }
        }
        if (lastNl < 0) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int lineStart = 0;
        long pos = 0;
        while (lineStart <= lastNl) {
            int nl = lineStart;
            while (nl <= lastNl && raw[nl] != '\n') nl++;
            if (pos >= start) {
                String line = new String(raw, lineStart, nl - lineStart, StandardCharsets.UTF_8);
                Map<String, Object> row = CanonicalJson.parseObject(line);
                if (row.containsKey("v")) {
                    long expectedCrc = CanonicalJson.asLong(row.remove("crc32"), "crc32");
                    long v = CanonicalJson.asLong(row.get("v"), "v");
                    long p = CanonicalJson.asLong(row.get("position"), "position");
                    if (v != 1L || p != pos || crc32(CanonicalJson.encodeBytes(row)) != expectedCrc) {
                        throw new IllegalArgumentException("invalid action record");
                    }
                }
                out.write(raw, lineStart, nl - lineStart + 1);
            }
            pos++;
            lineStart = nl + 1;
        }
        return out.toByteArray();
    }

    /** Sequential action state machine built over ActionLog. */
    static final class Actions {
        private final ActionLog log;
        private long position;
        private Map<String, Object> pending;
        private final List<Map<String, Object>> results = new ArrayList<>();
        private long elapsed;

        Actions(ActionLog log) throws IOException {
            this.log = log;
            for (Map<String, Object> row : log.poll(0)) {
                if (row.containsKey("v")) {
                    long p = CanonicalJson.asLong(row.get("position"), "position");
                    String st = CanonicalJson.asString(row.get("stream"), "stream");
                    if (p != position || !log.stream().equals(st))
                        throw new IllegalArgumentException("unexpected action log position");
                }
                if (!results.isEmpty() && CanonicalJson.asInt(results.get(results.size() - 1).get("exit"), "exit") != 0)
                    throw new IllegalArgumentException("action after failure");
                if (row.get("elapsedMs") instanceof Number) {
                    elapsed = Math.max(elapsed, ((Number) row.get("elapsedMs")).longValue());
                }
                if (!row.containsKey("v")) {
                    if (!"retry".equals(row.get("event"))) results.add(row);
                } else if ("intent".equals(row.get("event"))) {
                    String actionId = CanonicalJson.asString(row.get("actionId"), "actionId");
                    int attempt = CanonicalJson.asInt(row.get("attempt"), "attempt");
                    validate(actionId, attempt);
                    Object replaces = row.get("replaces");
                    Object expectedReplaces = pending == null ? null : pending.get("position");
                    if (!Objects.equals(replaces, expectedReplaces))
                        throw new IllegalArgumentException("invalid action predecessor");
                    pending = row;
                } else if ("result".equals(row.get("event"))
                           && pending != null
                           && Objects.equals(row.get("intentPosition"), pending.get("position"))
                           && Objects.equals(row.get("actionId"), pending.get("actionId"))
                           && Objects.equals(row.get("attempt"), pending.get("attempt"))) {
                    results.add(row);
                    pending = null;
                } else {
                    throw new IllegalArgumentException("unmatched action result");
                }
                position++;
            }
        }

        List<Map<String, Object>> results() { return results; }
        Map<String, Object> pending() { return pending; }
        long elapsed() { return elapsed; }
        void raiseElapsed(long ms) { if (ms > elapsed) elapsed = ms; }

        private void validate(String actionId, int attempt) {
            if (pending != null) {
                String pAction = CanonicalJson.asString(pending.get("actionId"), "actionId");
                int pAttempt = CanonicalJson.asInt(pending.get("attempt"), "attempt");
                if (!pAction.equals(actionId) || pAttempt >= attempt)
                    throw new IllegalArgumentException("conflicting action");
            }
            if (!results.isEmpty() && CanonicalJson.asInt(results.get(results.size() - 1).get("exit"), "exit") != 0)
                throw new IllegalArgumentException("action after failure");
            for (Map<String, Object> r : results) {
                if (actionId.equals(r.get("actionId")))
                    throw new IllegalArgumentException("action already completed");
            }
        }

        boolean begin(String actionId, int attempt, Map<String, Object> fields) throws IOException {
            validate(actionId, attempt);
            Map<String, Object> intent = new LinkedHashMap<>(fields);
            intent.put("actionId", actionId);
            intent.put("attempt", attempt);
            boolean mayRepeat = pending != null;
            intent.put("mayRepeatEffects", mayRepeat);
            if (pending != null) intent.put("replaces", pending.get("position"));
            long pos = log.commitIntent(position, intent);
            if (pos != position) throw new IllegalStateException("intent not committed at expected position");
            Map<String, Object> committed = new LinkedHashMap<>(intent);
            committed.put("position", pos);
            pending = committed;
            position++;
            return mayRepeat;
        }

        void finish(int rc, Map<String, Object> fields) throws IOException {
            if (pending == null) throw new IllegalStateException("missing intent");
            Map<String, Object> row = new LinkedHashMap<>(fields);
            row.put("actionId", pending.get("actionId"));
            row.put("attempt", pending.get("attempt"));
            row.put("intentPosition", pending.get("position"));
            row.put("exit", rc);
            long pos = log.appendResult(position, row);
            if (pos != position) throw new IllegalStateException("result not committed at expected position");
            results.add(row);
            pending = null;
            position++;
        }
    }
}
