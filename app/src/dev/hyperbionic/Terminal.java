package dev.hyperbionic;

import java.io.*;
import java.nio.ByteBuffer;

/** A live PTY. Use one reader thread. Closing the stream disconnects the command. */
public final class Terminal implements Closeable {
    private final Loopback connection;
    private volatile boolean done;
    private int exit, signal;

    Terminal(Loopback connection) throws IOException {
        this.connection = connection;
        try {
            connection.interactive();
        } catch (IOException e) {
            connection.close();
            throw e;
        }
    }

    private synchronized void send(int type, byte[] payload) throws IOException {
        if (done) throw new EOFException("terminal exited");
        if (payload.length > 1048576) throw new IllegalArgumentException("input exceeds 1 MiB");
        DataOutputStream out = connection.output;
        out.writeByte(type);
        out.writeInt(payload.length);
        out.write(payload);
        out.flush();
    }

    public void write(byte[] input) throws IOException { send(1, input); }
    public void eof() throws IOException { send(6, new byte[0]); }
    public void cancel() throws IOException { send(5, new byte[0]); }
    public void resize(int cols, int rows) throws IOException {
        if (cols < 10 || cols > 500 || rows < 4 || rows > 200)
            throw new IllegalArgumentException("terminal size");
        send(3, ByteBuffer.allocate(4).putShort((short)cols).putShort((short)rows).array());
    }

    /** Returns null only on a complete exit frame. A lost connection throws IOException. */
    public byte[] read() throws IOException {
        if (done) return null;
        DataInputStream in = connection.input;
        int type = in.readUnsignedByte(), length = in.readInt();
        if (type == 4 && length == 8) {
            exit = in.readInt();
            signal = in.readInt();
            done = true;
            return null;
        }
        if (type != 2 || length < 0 || length > 1048576) throw new IOException("invalid terminal frame");
        byte[] data = new byte[length];
        in.readFully(data);
        return data;
    }

    public int exitCode() {
        if (!done) throw new IllegalStateException("terminal still open");
        return exit;
    }

    public int signal() {
        if (!done) throw new IllegalStateException("terminal still open");
        return signal;
    }

    @Override public void close() throws IOException { connection.close(); }
}
