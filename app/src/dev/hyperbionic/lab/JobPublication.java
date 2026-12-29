package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.file.*;

/** Publish only a complete request. Concurrent identical submissions share one queue entry. */
final class JobPublication {
    enum Result { CREATED, REPLAY, CONFLICT }

    private JobPublication() {}

    static Result publish(Path staged, Path target, String digest, int seconds) throws IOException {
        try {
            Files.move(staged, target, StandardCopyOption.ATOMIC_MOVE);
            return Result.CREATED;
        } catch (FileSystemException exists) {
            // Android can report ENOTEMPTY as a plain FileSystemException on an atomic rename.
            if (!Files.isDirectory(target, LinkOption.NOFOLLOW_LINKS)
                    || !Files.isRegularFile(target.resolve("request.zip"), LinkOption.NOFOLLOW_LINKS))
                throw exists;
            return digest.equals(Files.readString(target.resolve("sha")).trim())
                    && Integer.toString(seconds).equals(Files.readString(target.resolve("seconds")).trim())
                    ? Result.REPLAY : Result.CONFLICT;
        }
    }
}
