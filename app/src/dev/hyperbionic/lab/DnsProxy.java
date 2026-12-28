package dev.hyperbionic.lab;

import android.net.DnsResolver;
import java.io.*;
import java.net.*;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.concurrent.*;

/**
 * Host-assisted guest DNS forwarder on 127.0.0.1:<ephemeral>.
 *
 * Guests send RFC 1035 DNS queries to 127.0.0.53:53 (configured in
 * rootfs/etc/resolv.conf with `# hb-dns-port <port>`). tawcroot rewrites
 * loopback connections/sends targeting 127.0.0.53:53 to 127.0.0.1:<port>,
 * and this proxy forwards raw wire queries through Android's DnsResolver
 * (obeying Wi-Fi, cellular, VPN, Private DNS, and system cache).
 */
final class DnsProxy implements Closeable {
    private static final int MAX_UDP = 4096;
    private static final int TIMEOUT_MS = 10_000;
    private final int port;
    private final DatagramSocket udp;
    private final ServerSocket tcp;
    private final ExecutorService workers;
    private volatile boolean closed;

    DnsProxy() throws IOException {
        InetAddress lo = InetAddress.getByAddress(new byte[] {127, 0, 0, 1});
        ServerSocket boundTcp = null;
        DatagramSocket boundUdp = null;
        for (int attempt = 0; attempt < 16; attempt++) {
            ServerSocket candidate = new ServerSocket(0, 32, lo);
            int p = candidate.getLocalPort();
            try {
                boundUdp = new DatagramSocket(p, lo);
                boundTcp = candidate;
                break;
            } catch (BindException busy) {
                candidate.close();
            }
        }
        if (boundTcp == null || boundUdp == null)
            throw new IOException("could not bind matching loopback UDP+TCP port for DNS proxy");
        tcp = boundTcp;
        udp = boundUdp;
        port = tcp.getLocalPort();
        workers = Executors.newCachedThreadPool(r -> {
            Thread t = new Thread(r, "hb-dns");
            t.setDaemon(true);
            return t;
        });
        workers.execute(this::udpLoop);
        workers.execute(this::tcpLoop);
    }

    int port() {
        return port;
    }

    void configure(Path rootfs) throws Exception {
        Path resolv = rootfs.resolve("etc/resolv.conf");
        Workspace.write(resolv, "# hb-dns-port " + port + "\nnameserver 127.0.0.53\n");
    }

    private static byte[] servfail(byte[] query) {
        if (query.length < 12) return new byte[0];
        byte[] reply = Arrays.copyOf(query, query.length);
        // Set QR=1 (response), preserve OPCODE and RD, clear AA/TC, set RA=1 and RCODE=2 (SERVFAIL).
        reply[2] = (byte) ((query[2] & 0x79) | 0x80);
        reply[3] = (byte) 0x82;
        // Zero ANCOUNT, NSCOUNT, ARCOUNT; preserve QDCOUNT only if we kept the question bytes intact.
        reply[6] = 0;
        reply[7] = 0;
        reply[8] = 0;
        reply[9] = 0;
        reply[10] = 0;
        reply[11] = 0;
        return reply;
    }

    private CompletableFuture<byte[]> resolveRaw(byte[] query) {
        CompletableFuture<byte[]> future = new CompletableFuture<>();
        try {
            DnsResolver.getInstance().rawQuery(
                null, query, DnsResolver.FLAG_EMPTY, workers, null,
                new DnsResolver.Callback<byte[]>() {
                    @Override public void onAnswer(byte[] answer, int rcode) {
                        future.complete(answer != null && answer.length >= 12 ? answer : servfail(query));
                    }
                    @Override public void onError(DnsResolver.DnsException error) {
                        future.complete(servfail(query));
                    }
                });
        } catch (Throwable t) {
            future.complete(servfail(query));
        }
        return future;
    }

    private void udpLoop() {
        byte[] buf = new byte[MAX_UDP];
        while (!closed) {
            try {
                DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                udp.receive(pkt);
                int len = pkt.getLength();
                if (len < 12) continue;
                byte[] query = Arrays.copyOfRange(pkt.getData(), pkt.getOffset(), pkt.getOffset() + len);
                SocketAddress client = pkt.getSocketAddress();
                resolveRaw(query).whenComplete((answer, err) -> {
                    if (closed || answer == null || answer.length == 0) return;
                    try {
                        udp.send(new DatagramPacket(answer, answer.length, client));
                    } catch (IOException ignored) {
                    }
                });
            } catch (IOException e) {
                if (closed) break;
            }
        }
    }

    private void tcpLoop() {
        while (!closed) {
            try {
                Socket client = tcp.accept();
                workers.execute(() -> handleTcp(client));
            } catch (IOException e) {
                if (closed) break;
            }
        }
    }

    private void handleTcp(Socket client) {
        try (Socket s = client) {
            s.setSoTimeout(TIMEOUT_MS);
            DataInputStream in = new DataInputStream(new BufferedInputStream(s.getInputStream()));
            DataOutputStream out = new DataOutputStream(new BufferedOutputStream(s.getOutputStream()));
            while (!closed) {
                int len;
                try {
                    len = in.readUnsignedShort();
                } catch (EOFException eof) {
                    return;
                }
                if (len < 12) return;
                byte[] query = new byte[len];
                in.readFully(query);
                byte[] answer;
                try {
                    answer = resolveRaw(query).get(TIMEOUT_MS, TimeUnit.MILLISECONDS);
                } catch (Exception e) {
                    answer = servfail(query);
                }
                if (answer == null || answer.length == 0 || answer.length > 65535) return;
                out.writeShort(answer.length);
                out.write(answer);
                out.flush();
            }
        } catch (IOException ignored) {
        }
    }

    @Override public void close() {
        closed = true;
        try { udp.close(); } catch (Exception ignored) {}
        try { tcp.close(); } catch (Exception ignored) {}
        workers.shutdownNow();
    }
}
