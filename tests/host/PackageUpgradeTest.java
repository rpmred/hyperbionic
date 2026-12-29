package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;

public final class PackageUpgradeTest {
    private static Path file(Path root, String rel, String data) throws IOException {
        Path path = root.resolve(rel);
        Files.createDirectories(path.getParent());
        return Files.writeString(path, data);
    }
    private static final String STATE = "var/lib/hyperbionic/";

    private static void inventory(Path old, String... files) throws IOException {
        file(old, STATE + "installed.json", CanonicalJson.encode(Map.of(
            "tool", Map.of("version", "1.2", "files", Arrays.asList(files)),
            "now-bundled", Map.of("version", "1", "files", List.of("/usr/bin/base")))));
    }

    private static Path stage(Path base) throws IOException {
        Path root = Files.createTempDirectory(base, "stage");
        file(root, STATE + "base-packages.json", "{\"now-bundled\":\"2\"}");
        file(root, "usr/bin/base", "bundled");
        return root;
    }

    private static void reject(Path old, Path next) throws IOException {
        try {
            PackageUpgrade.restore(old, next);
            throw new AssertionError("accepted invalid package payload");
        } catch (IOException expected) {
            assert Files.notExists(next.resolve(STATE + "installed.json"));
        }
    }

    private static void runtimeAlias(Path base) throws Exception {
        Path old = Files.createTempDirectory(base, "debian");
        Path interpreter = file(old, "usr/bin/python3.13", "debian");
        assert interpreter.toFile().setExecutable(true);
        Path alias = interpreter.resolveSibling("python3");
        Files.createSymbolicLink(alias, interpreter.getFileName());
        Path pip = file(old, "usr/bin/pip", "#!/usr/bin/python3\n");
        assert pip.toFile().setExecutable(true);
        file(old, STATE + "installed.json", CanonicalJson.encode(Map.of(
            "python3-minimal", Map.of("version", "1", "files", List.of("/usr/bin/python3")),
            "python3-pip", Map.of("version", "1", "files", List.of("/usr/bin/pip")),
            "python3.13-minimal", Map.of("version", "1", "files", List.of("/usr/bin/python3.13")))));
        Path next = stage(base);
        Path bundled = file(next, "opt/python/bin/python3", "bundled");
        Path fallback = Path.of("../../opt/python/bin/python3");
        Path link = Files.createSymbolicLink(next.resolve("usr/bin/python3"), fallback);
        Path bundledPip = file(next, "opt/python/bin/pip", "bundled pip");
        Path pipLink = Files.createSymbolicLink(next.resolve("usr/bin/pip"), Path.of("../../opt/python/bin/pip"));
        PackageUpgrade.restore(old, next);
        assert Files.readSymbolicLink(link).equals(interpreter.getFileName());
        assert Files.readString(link).equals("debian");
        assert Files.readString(bundled).equals("bundled");
        assert Files.readString(alias).equals("debian");
        assert !Files.isSymbolicLink(pipLink) && Files.isExecutable(pipLink);
        assert Files.readString(pipLink).equals(Files.readString(pip));
        assert Files.readString(bundledPip).equals("bundled pip");

        inventory(old, "/usr/bin/pip");
        Path reserved = stage(base);
        Files.createSymbolicLink(reserved.resolve("usr/bin/pip"), Path.of("../../opt/python/bin/other"));
        reject(old, reserved);
        assert pip.toFile().setExecutable(false, false);
        Path data = stage(base);
        Files.createSymbolicLink(data.resolve("usr/bin/pip"), Path.of("../../opt/python/bin/pip"));
        reject(old, data);

        // A missing package target or a path outside the bin directory is a collision.
        inventory(old, "/usr/bin/python3");
        for (String target : List.of("python3.13", "../bin/python3.13", "/usr/bin/python3.13")) {
            Files.delete(alias);
            Files.createSymbolicLink(alias, Path.of(target));
            Path bad = stage(base);
            Path original = Files.createSymbolicLink(bad.resolve("usr/bin/python3"), fallback);
            reject(old, bad);
            assert Files.readSymbolicLink(original).equals(fallback);
        }
    }

    public static void main(String[] args) throws Exception {
        Path base = Path.of(args[0]), old = Files.createDirectory(base.resolve("old"));
        runtimeAlias(base);
        Path program = file(old, "usr/bin/tool", "command");
        assert program.toFile().setExecutable(true);
        Files.createSymbolicLink(program.resolveSibling("alias"), Path.of("tool"));
        inventory(old, "/usr/bin/tool", "/usr/bin/alias");
        Path next = stage(base);
        PackageUpgrade.restore(old, next);
        assert Files.isExecutable(next.resolve("usr/bin/tool"));
        assert Files.readString(next.resolve("usr/bin/alias")).equals("command");
        assert Files.readString(next.resolve("usr/bin/base")).equals("bundled");
        assert CanonicalJson.parseObject(Files.readString(next.resolve(STATE + "installed.json")))
            .keySet().equals(Set.of("tool"));
        Files.writeString(next.resolve("usr/bin/tool"), "changed");
        assert Files.readString(program).equals("command");
        Files.createSymbolicLink(old.resolve("usr/redirect"), base);
        for (String path : List.of("/usr/bin/no-file", "/usr/bin/../bin/tool", "/work/data",
                "/usr/redirect/secret", "usr/bin/tool", "/var/lib/hyperbionic/installed.json")) {
            inventory(old, path);
            reject(old, stage(base));
        }
        inventory(old, "/usr/bin/tool");
        Path collision = stage(base);
        file(collision, "usr/bin/tool", "new");
        reject(old, collision);
        assert Files.readString(collision.resolve("usr/bin/tool")).equals("new");
        Path redirected = stage(base);
        Files.createSymbolicLink(redirected.resolve("usr/lib"), base);
        file(old, "usr/lib/secret", "data");
        inventory(old, "/usr/lib/secret");
        reject(old, redirected);
        assert Files.notExists(base.resolve("secret"));
    }
}
