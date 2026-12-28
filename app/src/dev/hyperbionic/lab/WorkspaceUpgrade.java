package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.Set;

/** Copy durable guest data into an unpublished image while holding the session lease. */
final class WorkspaceUpgrade {
    private WorkspaceUpgrade() {}

    // Packaged fixtures and the image-specific queue must never shadow new inputs.
    private static final Set<String> RESERVED = Set.of(".jobs", "tests", "projects", "sqlite");
    private static final LinkOption NOFOLLOW = LinkOption.NOFOLLOW_LINKS;

    private static void directory(Path dir) throws IOException {
        if (!Files.isDirectory(dir, NOFOLLOW)) throw new IOException("invalid workspace directory " + dir);
    }

    private static void idle(Path old, String boot) throws IOException {
        for (String marker : new String[]{"active-job", "claim", "quarantine", "tawcroot/intent"})
            if (Files.exists(old.resolve(marker), NOFOLLOW))
                throw new IOException("previous image needs recovery before upgrade: " + marker);
        try (Journal ignored = Journal.open(old.resolve(Journal.NAME), boot)) {
            // Opening without a claim rejects interrupted or unreadable records.
        }
        Path jobs = old.resolve("rootfs/work/.jobs");
        if (Files.notExists(jobs, NOFOLLOW)) return;
        directory(jobs);
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(jobs)) {
            for (Path job : entries) {
                if (job.endsWith(".pending")) {
                    directory(job);
                    try (DirectoryStream<Path> pending = Files.newDirectoryStream(job)) {
                        if (pending.iterator().hasNext()) throw new IOException("previous queue is pending");
                    }
                } else if (Files.exists(job.resolve("ready"), NOFOLLOW)) {
                    throw new IOException("previous queue is pending");
                }
            }
        }
    }

    static void inherit(Path base, Path stage, String boot) throws IOException {
        Path active = base.resolve("active");
        if (Files.notExists(active, NOFOLLOW)) return;
        String name = Files.readString(active).trim();
        if (!name.matches("g-[0-9a-f]{64}")) throw new IOException("invalid active image");
        Path old = base.resolve(name);
        directory(old);
        directory(old.resolve("rootfs"));
        Path work = old.resolve("rootfs/work");
        directory(work);
        directory(old.resolve("tawcroot"));
        if (!Files.readString(old.resolve("complete")).equals(name.substring(2)))
            throw new IOException("incomplete previous image");
        idle(old, boot);
        Path next = stage.resolve("rootfs/work");
        directory(next);
        PackageUpgrade.restore(old.resolve("rootfs"), stage.resolve("rootfs"));
        // Link tokens in guest directories reference the store next to the root.
        // Leave the original intact. Never import cached host paths or patched code.
        copy(old.resolve("tawcroot"), stage.resolve("tawcroot"), false);
        boolean sameTools = sameInventory(old, stage);
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(work)) {
            for (Path path : entries) {
                String leaf = path.getFileName().toString();
                if (RESERVED.contains(leaf)) continue;
                if (leaf.equals("spaces")) directory(path);
                copy(path, next.resolve(leaf), leaf.equals("spaces") && !sameTools);
            }
        }
    }

    private static boolean sameInventory(Path old, Path stage) throws IOException {
        String inventory = "rootfs/usr/share/hyperbionic/tools.json";
        Path a = old.resolve(inventory), b = stage.resolve(inventory);
        return Files.isRegularFile(a, NOFOLLOW) && Files.isRegularFile(b, NOFOLLOW)
            && Files.size(a) == Files.size(b)
            && Files.readString(a).equals(Files.readString(b));
    }

    private static void copy(Path source, Path target, boolean invalidate) throws IOException {
        Files.walkFileTree(source, new SimpleFileVisitor<Path>() {
            long untilCheck;
            Path destination(Path path) {
                return target.resolve(source.relativize(path));
            }

            @Override public FileVisitResult preVisitDirectory(Path path, BasicFileAttributes attrs)
                    throws IOException {
                // Only discard the platform-managed compiler cache. Package managers
                // verify their own content-addressed downloads against project locks.
                Path key = source.relativize(path);
                if (invalidate && key.getNameCount() == 3 && key.endsWith("home/go-cache"))
                    return FileVisitResult.SKIP_SUBTREE;
                Files.createDirectory(destination(path));
                return FileVisitResult.CONTINUE;
            }

            @Override public FileVisitResult visitFile(Path path, BasicFileAttributes attrs)
                    throws IOException {
                Path out = destination(path);
                if (attrs.isSymbolicLink()) {
                    Files.createSymbolicLink(out, Files.readSymbolicLink(path));
                } else if (attrs.isRegularFile()) {
                    if (untilCheck <= attrs.size()) {
                        long free = out.getParent().toFile().getUsableSpace();
                        if (free - (64L << 20) < attrs.size()) throw new IOException("upgrade needs more space");
                        untilCheck = Math.min(free - (64L << 20), 8L << 20);
                    }
                    untilCheck -= attrs.size();
                    Files.copy(path, out, NOFOLLOW, StandardCopyOption.COPY_ATTRIBUTES);
                } else {
                    throw new IOException("unsupported special file during upgrade: " + path);
                }
                return FileVisitResult.CONTINUE;
            }

            @Override public FileVisitResult postVisitDirectory(Path path, IOException error)
                    throws IOException {
                if (error != null) throw error;
                Path out = destination(path);
                Files.setLastModifiedTime(out, Files.getLastModifiedTime(path, NOFOLLOW));
                Files.setPosixFilePermissions(out, Files.getPosixFilePermissions(path, NOFOLLOW));
                return FileVisitResult.CONTINUE;
            }
        });
    }
}
