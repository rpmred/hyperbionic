package dev.hyperbionic.lab;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermission;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Atomic project version import, old-version pruning, and build-artifact export.
 * Replaces controller.py's install() and export() in native Java (zero Android deps).
 */
final class ProjectStore {
    static final long MAX_ARCHIVE_BYTES = 512L << 20;
    static final long FREE_MARGIN_BYTES = 64L << 20;
    static final int KEEP_PREVIOUS_VERSIONS = 1;

    private ProjectStore() {}

    static String checkName(String value) {
        if (value == null || !value.matches("[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}"))
            throw new IllegalArgumentException("invalid name: " + value);
        return value;
    }

    static String sha256(Path file) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        byte[] buf = new byte[65536];
        try (InputStream in = Files.newInputStream(file)) {
            for (int n; (n = in.read(buf)) != -1;) md.update(buf, 0, n);
        }
        return hex(md.digest());
    }

    static String sha256Bytes(byte[] data) throws Exception {
        return hex(MessageDigest.getInstance("SHA-256").digest(data));
    }

    static String hex(byte[] bytes) {
        char[] out = new char[bytes.length * 2];
        final char[] digits = "0123456789abcdef".toCharArray();
        for (int i = 0; i < bytes.length; i++) {
            int b = bytes[i] & 0xff;
            out[2 * i] = digits[b >>> 4];
            out[2 * i + 1] = digits[b & 0xf];
        }
        return new String(out);
    }

    /**
     * Extract {@code src/...} from {@code zipPath} into {@code projectDir/versions/<tmp>},
     * atomically switch {@code projectDir/current}, and prune stale directories in
     * {@code projectDir/versions/} (keeping current + {@link #KEEP_PREVIOUS_VERSIONS}
     * previous versions plus any explicitly protected revision hashes).
     */
    static void importArchive(Path zipPath, Path projectDir, String revision,
                              Set<String> keepRevisions, ActionLog.DirSync dirSync) throws Exception {
        Files.createDirectories(projectDir);
        Path versions = Files.createDirectories(projectDir.resolve("versions"));
        Path stage = Files.createTempDirectory(versions, "v-");
        try {
            long usable = projectDir.toFile().getUsableSpace();
            long limit = Math.min(MAX_ARCHIVE_BYTES, usable - FREE_MARGIN_BYTES);
            if (limit <= 0) throw new IOException("insufficient space or oversized archive");

            Map<String, Integer> modes = readUnixModes(zipPath);
            long totalWritten = 0;
            try (ZipFile zip = new ZipFile(zipPath.toFile())) {
                Enumeration<? extends ZipEntry> entries = zip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry item = entries.nextElement();
                    String name = item.getName();
                    if ("request.json".equals(name)) continue;
                    Path rel = validateEntryPath(name);
                    if (item.isDirectory()) {
                        Files.createDirectories(stage.resolve(rel));
                        continue;
                    }
                    long declared = item.getSize();
                    if (declared > limit - totalWritten)
                        throw new IOException("insufficient space or oversized archive");
                    Path target = stage.resolve(rel);
                    Files.createDirectories(target.getParent());
                    try (InputStream in = zip.getInputStream(item);
                         OutputStream out = Files.newOutputStream(target, StandardOpenOption.CREATE_NEW)) {
                        byte[] buf = new byte[65536];
                        for (int n; (n = in.read(buf)) != -1;) {
                            totalWritten += n;
                            if (totalWritten > limit)
                                throw new IOException("insufficient space or oversized archive");
                            out.write(buf, 0, n);
                        }
                    }
                    int mode = modes.getOrDefault(name, 0644);
                    applyMode(target, (mode & 0111) != 0);
                }
            }
            if (!Files.isDirectory(stage.resolve("src")))
                throw new IllegalArgumentException("empty project");
            Files.writeString(stage.resolve("revision"), revision, StandardCharsets.UTF_8);

            Path link = projectDir.resolve(".new");
            Files.deleteIfExists(link);
            Files.createSymbolicLink(link, projectDir.relativize(stage));
            Files.move(link, projectDir.resolve("current"),
                       StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            if (dirSync != null) dirSync.sync(projectDir);
        } catch (Throwable t) {
            deleteTree(stage);
            throw t;
        }
        pruneVersions(projectDir, stage.getFileName().toString(), keepRevisions);
    }

    static void pruneVersions(Path projectDir, String activeDirName, Set<String> keepRevisions) {
        Path versions = projectDir.resolve("versions");
        if (!Files.isDirectory(versions)) return;
        List<Path> candidates = new ArrayList<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(versions)) {
            for (Path entry : ds) {
                if (!Files.isDirectory(entry)) continue;
                String name = entry.getFileName().toString();
                if (name.equals(activeDirName)) continue;
                if (keepRevisions != null && !keepRevisions.isEmpty()) {
                    Path revFile = entry.resolve("revision");
                    if (Files.isRegularFile(revFile)) {
                        String rev = Files.readString(revFile, StandardCharsets.UTF_8).trim();
                        if (keepRevisions.contains(rev)) continue;
                    }
                }
                candidates.add(entry);
            }
        } catch (IOException ignored) {
            return;
        }
        // Sort newest-first so we keep the most recent KEEP_PREVIOUS_VERSIONS.
        candidates.sort((a, b) -> {
            try {
                return Long.compare(Files.getLastModifiedTime(b).toMillis(),
                                    Files.getLastModifiedTime(a).toMillis());
            } catch (IOException e) {
                return b.getFileName().toString().compareTo(a.getFileName().toString());
            }
        });
        for (int i = KEEP_PREVIOUS_VERSIONS; i < candidates.size(); i++) {
            deleteTree(candidates.get(i));
        }
    }

    static String exportArtifact(Path projectDir, String relativeFile, Path outFile) throws Exception {
        if (relativeFile == null || relativeFile.isEmpty() || relativeFile.contains("\0"))
            throw new IllegalArgumentException("invalid artifact");
        Path build = projectDir.resolve("build").toRealPath();
        Path target = build.resolve(relativeFile).toRealPath();
        if (!target.startsWith(build) || !Files.isRegularFile(target))
            throw new IllegalArgumentException("invalid artifact");
        Files.copy(target, outFile, StandardCopyOption.REPLACE_EXISTING);
        return sha256(outFile);
    }

    private static Path validateEntryPath(String entryName) {
        if (entryName.isEmpty() || entryName.startsWith("/") || entryName.contains("\0"))
            throw new IllegalArgumentException("unsafe path: " + entryName);
        Path p = Path.of(entryName);
        if (p.isAbsolute() || p.getNameCount() < 1 || !"src".equals(p.getName(0).toString()))
            throw new IllegalArgumentException("unsafe path: " + entryName);
        for (Path part : p) {
            if ("..".equals(part.toString()))
                throw new IllegalArgumentException("unsafe path: " + entryName);
        }
        return p;
    }

    private static void applyMode(Path target, boolean executable) throws IOException {
        Set<PosixFilePermission> perms = EnumSet.of(
            PosixFilePermission.OWNER_READ, PosixFilePermission.OWNER_WRITE,
            PosixFilePermission.GROUP_READ, PosixFilePermission.OTHERS_READ);
        if (executable) {
            perms.add(PosixFilePermission.OWNER_EXECUTE);
            perms.add(PosixFilePermission.GROUP_EXECUTE);
            perms.add(PosixFilePermission.OTHERS_EXECUTE);
        }
        Files.setPosixFilePermissions(target, perms);
    }

    /** Parse external file attributes from the ZIP central directory to preserve +x bits. */
    private static Map<String, Integer> readUnixModes(Path zipPath) throws IOException {
        Map<String, Integer> modes = new HashMap<>();
        try (RandomAccessFile raf = new RandomAccessFile(zipPath.toFile(), "r")) {
            long len = raf.length();
            int window = (int) Math.min(len, 65557);
            byte[] tail = new byte[window];
            raf.seek(len - window);
            raf.readFully(tail);
            int eocd = -1;
            for (int i = window - 22; i >= 0; i--) {
                if (tail[i] == 0x50 && tail[i + 1] == 0x4b
                    && tail[i + 2] == 0x05 && tail[i + 3] == 0x06) {
                    eocd = i;
                    break;
                }
            }
            if (eocd < 0) return modes;
            long cdSize = u32(tail, eocd + 12);
            long cdOffset = u32(tail, eocd + 16);
            if (cdOffset + cdSize > len || cdSize > (64L << 20)) return modes;
            byte[] cd = new byte[(int) cdSize];
            raf.seek(cdOffset);
            raf.readFully(cd);
            int p = 0;
            while (p + 46 <= cd.length) {
                if (cd[p] != 0x50 || cd[p + 1] != 0x4b
                    || cd[p + 2] != 0x01 || cd[p + 3] != 0x02) break;
                int nameLen = u16(cd, p + 28);
                int extraLen = u16(cd, p + 30);
                int commentLen = u16(cd, p + 32);
                long extAttr = u32(cd, p + 38);
                if (p + 46 + nameLen > cd.length) break;
                String name = new String(cd, p + 46, nameLen, StandardCharsets.UTF_8);
                modes.put(name, (int) ((extAttr >>> 16) & 0777));
                p += 46 + nameLen + extraLen + commentLen;
            }
        }
        return modes;
    }

    private static int u16(byte[] b, int off) {
        return (b[off] & 0xff) | ((b[off + 1] & 0xff) << 8);
    }

    private static long u32(byte[] b, int off) {
        return (b[off] & 0xffL)
            | ((b[off + 1] & 0xffL) << 8)
            | ((b[off + 2] & 0xffL) << 16)
            | ((b[off + 3] & 0xffL) << 24);
    }

    static void deleteTree(Path root) {
        if (!Files.exists(root, LinkOption.NOFOLLOW_LINKS)) return;
        try {
            if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)) {
                Files.deleteIfExists(root);
                return;
            }
            try (java.util.stream.Stream<Path> walk = Files.walk(root)) {
                Path[] all = walk.sorted(Comparator.reverseOrder()).toArray(Path[]::new);
                for (Path p : all) Files.deleteIfExists(p);
            }
        } catch (IOException ignored) {
        }
    }
}
