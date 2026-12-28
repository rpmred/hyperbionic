package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;

/** Expose the image's versioned headers through the project's normal cache. */
final class ProjectDefaults {
    private ProjectDefaults() {}

    static void seed(Path root, Path home) throws IOException {
        String catalog = "usr/share/hyperbionic/node-gyp";
        Path seeds = root.resolve(catalog);
        if (!Files.isDirectory(seeds, LinkOption.NOFOLLOW_LINKS)) return;
        Path cache = home;
        if (!Files.isDirectory(cache, LinkOption.NOFOLLOW_LINKS)) return;
        for (String part : new String[]{".cache", "node-gyp"}) {
            cache = cache.resolve(part);
            if (Files.notExists(cache, LinkOption.NOFOLLOW_LINKS)) Files.createDirectory(cache);
            if (!Files.isDirectory(cache, LinkOption.NOFOLLOW_LINKS)) return;
        }
        try (DirectoryStream<Path> entries = Files.newDirectoryStream(seeds)) {
            for (Path seed : entries) {
                String version = seed.getFileName().toString();
                if (!version.matches("[0-9]+[.][0-9]+[.][0-9]+")
                        || !Files.isDirectory(seed, LinkOption.NOFOLLOW_LINKS)) continue;
                Path link = cache.resolve(version);
                // Absolute guest path. Never resolve it against the host or replace a user's cache.
                if (Files.notExists(link, LinkOption.NOFOLLOW_LINKS))
                    Files.createSymbolicLink(link, Path.of("/", catalog, version));
            }
        }
    }
}
