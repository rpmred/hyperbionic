package dev.hyperbionic.lab;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

/** Host-JVM regression suite for CanonicalJson, SegmentedLog, ActionLog, and ProjectStore. */
final class WorkStoreTest {
    private static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
    }

    private static void testCanonicalJson() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("z", 1L);
        m.put("a", "hello\n\"world\"\u00e9");
        m.put("b", List.of(true, false, 42L));
        String encoded = CanonicalJson.encode(m);
        check(encoded.equals("{\"a\":\"hello\\n\\\"world\\\"\\u00e9\",\"b\":[true,false,42],\"z\":1}"),
              "canonical mismatch: " + encoded);
        Map<String, Object> parsed = CanonicalJson.parseObject(encoded);
        String rt = CanonicalJson.encode(parsed);
        check(rt.equals(encoded), "roundtrip mismatch:\n  orig=" + encoded + "\n  rt  =" + rt);
    }

    private static void testSegmentedLog(Path dir) throws IOException {
        Path job = Files.createDirectories(dir.resolve("segjob"));
        SegmentedLog log = new SegmentedLog(job, 256);
        byte[] payload = new byte[1025];
        Arrays.fill(payload, (byte) 'x');
        log.write(payload, 0, payload.length);
        check(log.first() == 256 && log.end() == 1025,
              "rotation window wrong: " + log.first() + ".." + log.end());
        check(!Files.exists(job.resolve("log.0")), "oldest segment not pruned");
        check(Files.size(job.resolve("log.1024")) == 1, "last segment size wrong");
        SegmentedLog.Slice s = SegmentedLog.read(job, 0);
        check(s.start == 256 && s.data.length == 769, "rotated read wrong: " + s.start + "/" + s.data.length);
        SegmentedLog.Slice tail = SegmentedLog.read(job, 900);
        check(tail.start == 900 && tail.data.length == 125, "tail read wrong");
    }

    private static void testActionLogAndTornRecovery(Path dir) throws IOException {
        Path job = Files.createDirectories(dir.resolve("actjob"));
        String stream = "0123456789abcdef0123456789abcdef";
        ActionLog log = new ActionLog(job, stream, null);
        ActionLog.Actions actions = new ActionLog.Actions(log);

        boolean repeat1 = actions.begin("act1", 1, Map.of("index", 1L, "stage", "compile", "elapsedMs", 10L));
        check(!repeat1, "first attempt must not mark repeat");
        // Simulate crash before result + torn trailing line written to events.
        Files.writeString(job.resolve("events"), "{\"partial", StandardCharsets.UTF_8, StandardOpenOption.APPEND);

        ActionLog log2 = new ActionLog(job, stream, null);
        ActionLog.Actions actions2 = new ActionLog.Actions(log2);
        actions2.raiseElapsed(500L);
        check(actions2.elapsed() == 500L, "elapsed alignment failed");
        check(actions2.pending() != null && "act1".equals(actions2.pending().get("actionId")),
              "pending intent lost");
        boolean repeat2 = actions2.begin("act1", 2, Map.of("index", 1L, "stage", "compile", "elapsedMs", 500L));
        check(repeat2, "second attempt must mark mayRepeatEffects");
        actions2.finish(0, Map.of("index", 1L, "stage", "compile", "completed", 1L, "elapsedMs", 650L));

        byte[] verified = ActionLog.readVerifiedLines(job, 0);
        String[] lines = new String(verified, StandardCharsets.UTF_8).trim().split("\n");
        check(lines.length == 3, "expected 3 verified lines, got " + lines.length);

        // Corrupt 1 byte in events and confirm CRC32 rejects it.
        byte[] raw = Files.readAllBytes(job.resolve("events"));
        raw[10] ^= 0x01;
        Path badJob = Files.createDirectories(dir.resolve("badjob"));
        Files.write(badJob.resolve("events"), raw);
        boolean rejected = false;
        try {
            ActionLog.readVerifiedLines(badJob, 0);
        } catch (IllegalArgumentException expected) {
            rejected = true;
        }
        check(rejected, "corrupted CRC32 was not rejected");
    }

    private static Path makeZip(Path path, Map<String, byte[]> files) throws IOException {
        try (ZipOutputStream z = new ZipOutputStream(Files.newOutputStream(path))) {
            for (Map.Entry<String, byte[]> e : files.entrySet()) {
                z.putNextEntry(new ZipEntry(e.getKey()));
                z.write(e.getValue());
                z.closeEntry();
            }
        }
        return path;
    }

    private static void testProjectStorePruningAndExport(Path dir) throws Exception {
        Path project = dir.resolve("spaces/demo");
        String protectedRev = null;
        for (int i = 1; i <= 5; i++) {
            Path zip = makeZip(dir.resolve("rev" + i + ".zip"), Map.of(
                "request.json", "{\"action\":\"import\",\"project\":\"demo\"}".getBytes(StandardCharsets.UTF_8),
                "src/hello.txt", ("v" + i).getBytes(StandardCharsets.UTF_8)));
            String rev = ProjectStore.sha256(zip);
            if (i == 2) protectedRev = rev;
            Set<String> keep = i >= 2 ? Set.of(protectedRev) : Set.of();
            ProjectStore.importArchive(zip, project, rev, keep, null);
            Thread.sleep(15);
        }
        check("v5".equals(Files.readString(project.resolve("current/src/hello.txt"))), "current not v5");
        // Should retain current (v5) + 1 previous (v4) + protected (v2) = 3 dirs, pruning v1 and v3.
        List<Path> dirs = new ArrayList<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(project.resolve("versions"))) {
            for (Path p : ds) if (Files.isDirectory(p)) dirs.add(p);
        }
        check(dirs.size() == 3, "expected 3 version dirs after pruning, got " + dirs.size());

        // Unsafe traversal must fail without changing current.
        Path evil = makeZip(dir.resolve("evil.zip"), Map.of(
            "request.json", "{\"action\":\"import\",\"project\":\"demo\"}".getBytes(StandardCharsets.UTF_8),
            "src/../../escape", "bad".getBytes(StandardCharsets.UTF_8)));
        boolean failed = false;
        try {
            ProjectStore.importArchive(evil, project, "deadbeef", Set.of(), null);
        } catch (IllegalArgumentException expected) {
            failed = true;
        }
        check(failed, "traversal zip was accepted");
        check("v5".equals(Files.readString(project.resolve("current/src/hello.txt"))), "current clobbered");

        // Export inside build/ succeeds; escaping to current/src fails.
        Path build = Files.createDirectories(project.resolve("build"));
        Files.writeString(build.resolve("out.bin"), "artifact-data");
        Path exported = dir.resolve("exported");
        String sha = ProjectStore.exportArtifact(project, "out.bin", exported);
        check(sha.equals(ProjectStore.sha256Bytes("artifact-data".getBytes(StandardCharsets.UTF_8))), "export sha");
        boolean escapeBlocked = false;
        try {
            ProjectStore.exportArtifact(project, "../current/src/hello.txt", exported);
        } catch (IllegalArgumentException expected) {
            escapeBlocked = true;
        }
        check(escapeBlocked, "export path escape was not blocked");
    }

    private static void testUrlValidator() {
        check(
            "http://127.0.0.1:8080/callback?code=abc&state=xyz".equals(
                UrlValidator.validateHttpUrl("  http://127.0.0.1:8080/callback?code=abc&state=xyz  ")),
            "valid loopback http rejected");
        check(
            "https://github.com/login/oauth/authorize?client_id=1".equals(
                UrlValidator.validateHttpUrl("https://github.com/login/oauth/authorize?client_id=1")),
            "valid https rejected");
        String[] bad = {
            null, "", "   ", "file:///etc/passwd", "javascript:alert(1)",
            "intent://scan/#Intent;end", "content://dev.hyperbionic.lab.work/x",
            "http://127.0.0.1/a\nb", "https:///nohost", "ftp://example.com/a"
        };
        for (String u : bad) {
            boolean rejected = false;
            try {
                UrlValidator.validateHttpUrl(u);
            } catch (IllegalArgumentException expected) {
                rejected = true;
            }
            check(rejected, "unsafe url accepted: " + u);
        }
    }

    public static void main(String[] args) throws Exception {
        Path dir = Path.of(args[0]);
        testCanonicalJson();
        testUrlValidator();
        testSegmentedLog(dir);
        testActionLogAndTornRecovery(dir);
        testProjectStorePruningAndExport(dir);
        System.out.println("workstore=ok");
    }
}
