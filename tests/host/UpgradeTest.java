package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;

public final class UpgradeTest {
    private static Path file(Path root, String path, String data) throws IOException {
        Path out = root.resolve(path);
        Files.createDirectories(out.getParent());
        return Files.writeString(out, data);
    }

    private static void reject(Path base, Path stage) throws IOException {
        try {
            WorkspaceUpgrade.inherit(base, stage, "boot");
            throw new AssertionError("accepted an unsafe migration");
        } catch (IOException expected) {
            assert Files.notExists(stage.resolve("tawcroot"));
        }
    }

    public static void main(String[] args) throws Exception {
        Path base = Path.of(args[0]);
        String digest = "a".repeat(64);
        String image = "g-" + digest;
        String inventory = "rootfs/usr/share/hyperbionic/tools.json";
        Path old = base.resolve(image), stage = base.resolve("staged");
        Path work = Files.createDirectories(old.resolve("rootfs/work"));
        Path next = Files.createDirectories(stage.resolve("rootfs/work"));
        WorkspaceUpgrade.inherit(base, stage, "boot");
        file(base, "active", "../other");
        reject(base, stage);
        file(base, "active", image);
        file(old, "complete", digest);
        file(old, "tawcroot/link/object", "linked");
        file(old, "tawcroot.shim/stale", "old code");
        file(old, inventory, "v1");
        file(stage, inventory, "v1");
        Path journal = old.resolve(Journal.NAME);
        file(old, Journal.NAME, "damaged");
        reject(base, stage);
        Journal.create(journal);
        try (Journal jobs = Journal.open(journal, "boot")) {
            jobs.begin("running");
        }
        reject(base, stage);
        Journal.create(journal);
        for (String marker : new String[]{"active-job", "claim", "tawcroot/intent", "quarantine",
                "rootfs/work/.jobs/.pending/submission", "rootfs/work/.jobs/request/ready"}) {
            Path markerFile = file(old, marker, "job");
            reject(base, stage);
            Files.delete(markerFile);
        }
        file(work, "tests/test", "old");
        file(next, "tests/test", "new");
        Path script = file(work, "spaces/p/build/script", "run");
        assert script.toFile().setExecutable(true);
        Path link = Path.of("tawcroot:link:object");
        Files.createSymbolicLink(work.resolve("spaces/p/link"), link);
        Files.createSymbolicLink(work.resolve("spaces/p/current"), Path.of("versions/v-one"));
        file(work, "spaces/p/home/go-cache/object", "compiled");
        file(work, "spaces/p/home/.npm/package", "tarball");
        file(work, "file", "before");
        WorkspaceUpgrade.inherit(base, stage, "boot");
        assert Files.readString(next.resolve("file")).equals("before");
        file(next, "file", "after");
        assert Files.readString(work.resolve("file")).equals("before");
        assert Files.readString(next.resolve("tests/test")).equals("new");
        assert Files.isExecutable(next.resolve("spaces/p/build/script"));
        assert Files.readSymbolicLink(next.resolve("spaces/p/link")).equals(link);
        assert Files.readSymbolicLink(next.resolve("spaces/p/current")).equals(Path.of("versions/v-one"));
        assert Files.readString(stage.resolve("tawcroot/link/object")).equals("linked");
        assert Files.notExists(stage.resolve("tawcroot.shim"));
        assert Files.notExists(next.resolve(".jobs"));
        assert Files.exists(next.resolve("spaces/p/home/go-cache/object"));
        Path changed = base.resolve("changed");
        file(changed, inventory, "v2");
        Files.createDirectories(changed.resolve("rootfs/work"));
        WorkspaceUpgrade.inherit(base, changed, "boot");
        Path home = changed.resolve("rootfs/work/spaces/p/home");
        assert Files.notExists(home.resolve("go-cache"));
        assert Files.exists(home.resolve(".npm/package"));

        Path root = changed.resolve("rootfs");
        String seed = "usr/share/hyperbionic/node-gyp/1.2.3";
        Files.createDirectories(root.resolve(seed));
        Path outside = Files.createDirectory(base.resolve("outside"));
        Files.createSymbolicLink(home.resolve(".cache"), outside);
        ProjectDefaults.seed(root, home);
        assert Files.notExists(outside.resolve("node-gyp"));
        Files.delete(home.resolve(".cache"));
        ProjectDefaults.seed(root, home);
        Path cache = home.resolve(".cache/node-gyp/1.2.3");
        assert Files.readSymbolicLink(cache).equals(Path.of("/", seed));
        Files.delete(cache);
        file(cache, "installVersion", "custom");
        ProjectDefaults.seed(root, home);
        assert Files.readString(cache.resolve("installVersion")).equals("custom");
    }
}
