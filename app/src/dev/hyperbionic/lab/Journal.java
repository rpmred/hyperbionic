package dev.hyperbionic.lab;

import java.io.Closeable;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.zip.CRC32;

/**
 * Says durably whether a job may have been cut short. Two pages of one file take turns, so
 * the record before the newest is never the one being written.
 *
 * A job starts only once storage holds a record that isn't idle. Only the first of several
 * jobs has to wait for that: between them the record names this boot of the device instead.
 * That survives the death of the app. After a loss of power it counts as cut short, like the
 * record of a job, so it doesn't matter which of the two got to storage. Once no more jobs
 * follow, settle() makes the record idle, also without waiting: if power is lost first, the
 * last job counts as cut short, which is also when files it wrote may be missing. Any page
 * that is damaged or out of turn counts too.
 */
final class Journal implements Closeable {
    static final String NAME = "jobs";
    private static final int PAGE = 4096, HEADER = 24, MAX_ID = 256;
    private static final long MAGIC = 0x48424a4f42530001L;
    private static final int IDLE = 1, ACTIVE = 2, BETWEEN = 3;
    private final FileChannel file;
    private final String boot;
    private long last;
    /** Storage holds a record since the last idle one, so no idle one can be the newest there. */
    boolean open;

    private Journal(FileChannel channel, String boot) {
        file = channel;
        this.boot = boot;
    }

    private static ByteBuffer page(long turn, int state, String id) {
        byte[] name = id.getBytes(StandardCharsets.UTF_8);
        if (name.length > MAX_ID)
            throw new IllegalArgumentException("job name too long");
        ByteBuffer b = ByteBuffer.allocate(PAGE);
        b.putLong(MAGIC).putLong(turn).putInt(state).putInt(name.length).put(name);
        b.putInt(PAGE - 4, checksum(b)).rewind();
        return b;
    }

    private static int checksum(ByteBuffer page) {
        CRC32 crc = new CRC32();
        crc.update(page.array(), page.arrayOffset(), PAGE - 4);
        return (int) crc.getValue();
    }

    private static void write(FileChannel to, ByteBuffer page, long turn) throws IOException {
        long at = turn % 2 * PAGE;
        while (page.hasRemaining()) at += to.write(page, at);
    }

    /** A file with no job in it, not yet at its place. The caller makes the move durable. */
    static void create(Path path) throws IOException {
        try (FileChannel c = FileChannel.open(path, StandardOpenOption.WRITE,
                 StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING)) {
            for (long turn = 0; turn < 2; turn++) write(c, page(turn, IDLE, ""), turn);
            c.force(true);
        }
    }

    /**
     * Throws Interrupted unless every job recorded there is known to have ended. `boot` is
     * different each time the device starts.
     */
    static Journal open(Path path, String boot) throws IOException {
        return open(path, boot, null);
    }

    // Only the owner of the matching durable claim can continue an ACTIVE job.
    static Journal open(Path path, String boot, String claim) throws IOException {
        FileChannel c = FileChannel.open(path, StandardOpenOption.READ, StandardOpenOption.WRITE);
        try {
            Journal journal = new Journal(c, boot);
            journal.load(claim);
            return journal;
        } catch (IOException | RuntimeException e) {
            c.close();
            throw e;
        }
    }

    private void load(String claim) throws IOException {
        ByteBuffer all = ByteBuffer.allocate(2 * PAGE + 1);
        while (all.hasRemaining() && file.read(all, all.position()) > 0) {
        }
        if (all.position() != 2 * PAGE)
            throw new Interrupted("job record has the wrong size");
        long[] turns = new long[2];
        int[] states = new int[2];
        String[] ids = new String[2];
        for (int i = 0; i < 2; i++) {
            ByteBuffer b = ByteBuffer.wrap(java.util.Arrays.copyOfRange(
                all.array(), i * PAGE, (i + 1) * PAGE));
            int sum = checksum(b);
            long magic = b.getLong();
            turns[i] = b.getLong();
            states[i] = b.getInt();
            int size = b.getInt();
            if (magic != MAGIC || b.getInt(PAGE - 4) != sum || turns[i] < 0 || turns[i] % 2 != i
                || size < 0 || size > MAX_ID || states[i] < IDLE || states[i] > BETWEEN)
                throw new Interrupted("job record damaged");
            ids[i] = new String(b.array(), HEADER, size, StandardCharsets.UTF_8);
        }
        if (Math.abs(turns[0] - turns[1]) != 1)
            throw new Interrupted("job record incomplete");
        int newest = turns[0] > turns[1] ? 0 : 1;
        if (states[newest] == ACTIVE && !ids[newest].equals(claim))
            throw new Interrupted(ids[newest]);
        if (states[newest] == BETWEEN && !ids[newest].equals(boot))
            throw new Interrupted("device stopped right after a job");
        open = states[newest] == BETWEEN;
        last = turns[newest];
    }

    void begin(String id) throws IOException {
        write(file, page(last + 1, ACTIVE, id), last + 1);
        if (!open)
            file.force(false);
        open = true;
        last++;
    }

    // Workbench commits a terminal result before releasing its durable claim.
    void finish() throws IOException {
        write(file, page(last + 1, IDLE, ""), last + 1);
        file.force(false);
        open = false;
        last++;
    }

    void end() throws IOException {
        write(file, page(last + 1, BETWEEN, boot), last + 1);
        last++;
    }

    /** No job is running, and none is about to. */
    void settle() throws IOException {
        if (!open)
            return;
        write(file, page(last + 1, IDLE, ""), last + 1);
        open = false;
        last++;
    }

    @Override
    public void close() throws IOException {
        file.close();
    }

    static final class Interrupted extends IOException {
        Interrupted(String detail) {
            super(detail);
        }
    }
}
