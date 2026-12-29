package dev.hyperbionic.lab;

import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import static dev.hyperbionic.lab.JobPublication.Result;

public final class PublicationCheck {
    private static Result attempt(Path dir, String digest, int seconds) throws Exception {
        Path staged = Files.createTempDirectory(dir, "pending");
        Files.writeString(staged.resolve("sha"), digest);
        Files.writeString(staged.resolve("seconds"), seconds + "\n");
        Files.writeString(staged.resolve("request.zip"), "original");
        return JobPublication.publish(staged, dir.resolve("job"), digest, seconds);
    }

    public static void main(String[] args) throws Exception {
        Path root = Files.createTempDirectory(Path.of(args[0]), "publish");
        ExecutorService pool = Executors.newFixedThreadPool(4);
        try {
            List<Future<Result>> submissions = new ArrayList<>();
            for (int i = 0; i < 8; i++) submissions.add(pool.submit(() -> attempt(root, "first", 30)));
            List<Result> outcomes = new ArrayList<>();
            for (Future<Result> result : submissions) outcomes.add(result.get());
            if (Collections.frequency(outcomes, Result.CREATED) != 1
                    || Collections.frequency(outcomes, Result.REPLAY) != 7
                    || attempt(root, "different", 30) != Result.CONFLICT
                    || attempt(root, "first", 31) != Result.CONFLICT
                    || !Files.readString(root.resolve("job/sha")).equals("first"))
                throw new AssertionError(outcomes);
            Files.delete(root.resolve("job/request.zip"));
            try {
                attempt(root, "first", 30);
                throw new AssertionError("incomplete job acknowledged");
            } catch (FileSystemException expected) {}
            System.out.println("atomic submission: 1 creation, 7 replays, 2 conflicts, incomplete job rejected");
        } finally {
            pool.shutdownNow();
        }
    }
}
