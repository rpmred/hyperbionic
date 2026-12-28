package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;

/** Restore installed package payloads offline, inside the unpublished image only. */
final class PackageUpgrade {
    private static final LinkOption NOFOLLOW = LinkOption.NOFOLLOW_LINKS;
    private static final Path STATE = Path.of("var/lib/hyperbionic");
    private static final Set<String> SYSTEM = Set.of("usr", "opt", "etc", "var");

    private PackageUpgrade() {}

    // Never let a guest link redirect a host copy. Only a leaf may itself be a link.
    private static Path directory(Path root, Path relative, boolean create) throws IOException {
        for (Path part : relative) {
            root = root.resolve(part);
            if (Files.notExists(root, NOFOLLOW)) {
                if (!create) return null;
                Files.createDirectory(root);
            }
            if (!Files.isDirectory(root, NOFOLLOW))
                throw new IOException("invalid package directory " + relative);
        }
        return root;
    }

    private static Map<String, Object> read(Path path) throws IOException {
        if (!Files.isRegularFile(path, NOFOLLOW) || Files.size(path) > (32L << 20))
            throw new IOException("invalid package inventory " + path.getFileName());
        return CanonicalJson.parseObject(Files.readString(path));
    }

    private static Path relative(String name) throws IOException {
        Path path = Path.of(name);
        if (!path.isAbsolute() || path.getNameCount() < 2 || !name.equals(path.normalize().toString()))
            throw new IOException("invalid package path " + name);
        Path relative = path.subpath(0, path.getNameCount());
        if (!SYSTEM.contains(relative.getName(0).toString()) || relative.startsWith(STATE)
                || relative.startsWith("usr/share/hyperbionic") || relative.startsWith("var/cache/hb-apt"))
            throw new IOException("reserved package path " + name);
        return relative;
    }

    static void restore(Path old, Path next) throws IOException {
        Path previous = directory(old, STATE, false);
        if (previous == null || Files.notExists(previous.resolve("installed.json"), NOFOLLOW)) return;
        Map<String, Object> packages = read(previous.resolve("installed.json"));
        Path state = directory(next, STATE, true);
        Map<String, Object> base = read(state.resolve("base-packages.json"));
        Map<String, Object> restored = new TreeMap<>();
        Set<Path> copied = new HashSet<>();
        for (Map.Entry<String, Object> entry : packages.entrySet()) {
            String name = entry.getKey();
            // The new signed base owns packages promoted into the image.
            if (base.containsKey(name)) continue;
            if (!(entry.getValue() instanceof Map)) throw new IOException("invalid package " + name);
            Map<?, ?> record = (Map<?, ?>)entry.getValue();
            Object files = record.get("files");
            if (!(files instanceof List) || !(record.get("version") instanceof String))
                throw new IOException("invalid inventory for " + name);
            for (Object file : (List<?>)files) {
                Path rel = relative(CanonicalJson.asString(file, "file"));
                if (!copied.add(rel)) continue;
                if (directory(old, rel.getParent(), false) == null)
                    throw new IOException("missing package directory " + rel);
                directory(next, rel.getParent(), true);
                Path src = old.resolve(rel), dst = next.resolve(rel);
                if (Files.exists(dst, NOFOLLOW))
                    throw new IOException("package " + name + " conflicts with new image at " + rel);
                if (Files.isSymbolicLink(src)) {
                    Files.createSymbolicLink(dst, Files.readSymbolicLink(src));
                } else if (Files.isRegularFile(src, NOFOLLOW)) {
                    if (dst.getParent().toFile().getUsableSpace() - (64L << 20) < Files.size(src))
                        throw new IOException("package restore needs more space");
                    Files.copy(src, dst, NOFOLLOW, StandardCopyOption.COPY_ATTRIBUTES);
                } else {
                    throw new IOException("missing or special package file " + rel);
                }
            }
            restored.put(name, record);
        }
        // Publish receipts only after all payloads. Workspace publishes the whole stage atomically.
        Files.writeString(state.resolve("installed.json"), CanonicalJson.encode(restored) + "\n",
            StandardOpenOption.CREATE_NEW);
    }
}
