package dev.hyperbionic.lab;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.util.*;

/** Every state the two pages can be left in, by hand and by killing the process. */
final class JournalTest {
    private static void check(boolean ok, String what) {
        if (!ok)
            throw new AssertionError(what);
    }

    private static final String BOOT = "one boot";

    private static String state(Path p) throws IOException {
        return state(p, BOOT);
    }

    private static String state(Path p, String boot) throws IOException {
        try (Journal j = Journal.open(p, boot)) {
            return "ended";
        } catch (Journal.Interrupted e) {
            return e.getMessage();
        }
    }

    private static Path fresh(Path dir) throws IOException {
        Path p = dir.resolve(Journal.NAME);
        Journal.create(p);
        return p;
    }

    /**
     * Any mix of the pages written since the last sync can be what storage holds. From the
     * start of a job until the record is idle again, no mix may pass for an orderly end.
     */
    private static void powerLoss(Path dir) throws IOException {
        Path p = fresh(dir);
        Random random = new Random(1);
        // For each page, what may be on storage.
        List<Set<ByteBuffer>> pages = List.of(new HashSet<>(), new HashSet<>());
        int syncs = 0, orderly = 0;
        try (Journal j = Journal.open(p, BOOT)) {
            boolean idle = true;
            for (int step = 0; step < 400; step++) {
                boolean waits = step % 2 == 0 && !j.open;
                if (step % 2 == 0) {
                    j.begin("job");
                    idle = false;
                } else {
                    j.end();
                    if (random.nextInt(4) == 0) {
                        note(p, pages);
                        j.settle();
                        idle = true;
                    }
                }
                if (waits) {
                    syncs++;
                    for (Set<ByteBuffer> page : pages) page.clear();
                }
                note(p, pages);
                byte[] now = Files.readAllBytes(p);
                check(state(p).equals(step % 2 == 0 ? "job" : "ended"), "app died in step " + step);
                for (ByteBuffer first : pages.get(0))
                    for (ByteBuffer second : pages.get(1)) {
                        byte[] mix = Arrays.copyOf(first.array(), 8192);
                        System.arraycopy(second.array(), 0, mix, 4096, 4096);
                        Files.write(p, mix);
                        boolean ended = state(p, "another boot").equals("ended");
                        check(idle || !ended, "power lost in step " + step);
                        orderly += ended ? 1 : 0;
                    }
                Files.write(p, now);
            }
        }
        check(syncs > 20 && syncs < 100 && orderly > 0, syncs + " syncs, " + orderly + " orderly");
    }

    private static void note(Path p, List<Set<ByteBuffer>> pages) throws IOException {
        byte[] now = Files.readAllBytes(p);
        for (int i = 0; i < 2; i++)
            pages.get(i).add(ByteBuffer.wrap(Arrays.copyOfRange(now, i * 4096, (i + 1) * 4096)));
    }

    private static void kill(Path dir, String phase) throws Exception {
        Path p = fresh(dir);
        Process child = new ProcessBuilder(
            Path.of(System.getProperty("java.home"), "bin/java").toString(), "-cp",
            System.getProperty("java.class.path"), "dev.hyperbionic.lab.JournalTest", phase,
            p.toString()).inheritIO().start();
        check(child.waitFor() == 137, "child was not killed");
        check(state(p).equals(phase.equals("during") ? "third" : "ended"), "killed " + phase);
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 2) {
            Journal j = Journal.open(Path.of(args[1]), BOOT);
            for (String id : new String[] {"first", "second"}) {
                j.begin(id);
                j.end();
            }
            if (args[0].equals("during"))
                j.begin("third");
            new ProcessBuilder("kill", "-9", "" + ProcessHandle.current().pid()).start().waitFor();
            Thread.sleep(10000);
            return;
        }
        Path dir = Path.of(args[0]);
        Path p = fresh(dir);
        check(state(p).equals("ended"), "new");

        // What storage may hold after each step, if some of the unsynced pages got there.
        List<byte[]> after = new ArrayList<>();
        after.add(Files.readAllBytes(p));
        try (Journal j = Journal.open(p, BOOT)) {
            for (int i = 0; i < 6; i++) {
                j.begin("job" + i);
                after.add(Files.readAllBytes(p));
                check(state(p).equals("job" + i), "during job " + i);
                j.end();
                after.add(Files.readAllBytes(p));
                check(state(p).equals("ended"), "after job " + i);
            }
        }
        for (int i = 1; i < after.size(); i++) {
            byte[] old = after.get(i - 1), now = after.get(i);
            int at = (i + 1) % 2 * 4096;
            check(Arrays.equals(old, 4096 - at, 8192 - at, now, 4096 - at, 8192 - at),
                "step " + i + " changed both pages");
            // Any part of the page written: the old state, the new one, or a stop.
            for (int cut = 0; cut <= 4096; cut += 7) {
                byte[] torn = old.clone();
                System.arraycopy(now, at, torn, at, cut);
                Files.write(p, torn);
                String s = state(p);
                boolean jobStarted = i % 2 == 0;
                check(jobStarted ? !s.equals("ended") || cut >= 4089
                                 : s.equals("ended") || s.contains("record") || s.startsWith("job"),
                    "torn at " + cut + " in step " + i + ": " + s);
            }
        }
        // The end of job 0 lost, the record of job 1 kept, and the other way round.
        byte[] lost = after.get(3).clone();
        System.arraycopy(after.get(0), 4096, lost, 4096, 4096);
        Files.write(p, lost);
        check(!state(p).equals("ended"), "skipped turn admitted");

        byte[] good = after.get(2);
        for (int bit = 0; bit < 8192 * 8; bit += 13) {
            byte[] bad = good.clone();
            bad[bit / 8] ^= (byte) (1 << bit % 8);
            Files.write(p, bad);
            check(state(p).equals("job record damaged"), "bit " + bit);
        }
        for (int size : new int[] {0, 1, 4096, 8191, 8193, 12288}) {
            Files.write(p, Arrays.copyOf(good, size));
            check(state(p).equals("job record has the wrong size"), "size " + size);
        }
        Files.write(p, new byte[8192]);
        check(state(p).equals("job record damaged"), "zeros");
        byte[] swapped = new byte[8192];
        System.arraycopy(good, 0, swapped, 4096, 4096);
        System.arraycopy(good, 4096, swapped, 0, 4096);
        Files.write(p, swapped);
        check(state(p).equals("job record damaged"), "swapped");
        String claim = "work:compile:" + "a".repeat(64);
        fresh(dir);
        try (Journal j = Journal.open(p, BOOT)) {
            j.begin(claim);
        }
        check(state(p).equals(claim), "ordinary worker claimed a build");
        try (Journal j = Journal.open(p, BOOT, claim + "b")) {
            throw new AssertionError("admitted a different claim");
        } catch (Journal.Interrupted expected) {
            check(expected.getMessage().equals(claim), "lost ownership");
        }
        try (Journal j = Journal.open(p, "next boot", claim)) {
            j.begin(claim);
        }
        check(state(p).equals(claim), "second crash lost claim");
        try (Journal j = Journal.open(p, "next boot", claim)) {
            j.begin(claim);
            j.finish();
        }
        check(state(p).equals("ended"), "terminal state lost on reboot");
        powerLoss(dir);
        kill(dir, "during");
        kill(dir, "between");
        System.out.println("journal=ok");
    }
}
