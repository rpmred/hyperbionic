package dev.hyperbionic.lab;

import android.net.LocalServerSocket;
import android.net.LocalSocket;
import java.io.*;
import java.net.InetAddress;
import java.net.UnknownHostException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

// Companion to linux/nss_hb.c. Only the developer package starts this service.
final class AndroidResolver implements Closeable {
    final String name = "hb-" + UUID.randomUUID();
    private final LocalServerSocket server;

    AndroidResolver() throws IOException {
        server = new LocalServerSocket(name);
        new Thread(this::serve, "hb-resolver").start();
    }

    private void serve() {
        for (;;) {
            LocalSocket client;
            try {
                client = server.accept();
            } catch (IOException stopped) {
                return;
            }
            try (LocalSocket socket = client) {
                if (socket.getPeerCredentials().getUid() != android.os.Process.myUid())
                    continue;
                socket.setSoTimeout(2500);
                DataInputStream in = new DataInputStream(socket.getInputStream());
                byte[] query = new byte[in.readUnsignedByte()];
                in.readFully(query);
                String host = new String(query, StandardCharsets.US_ASCII);
                OutputStream out = socket.getOutputStream();
                if (!host.matches("[a-zA-Z0-9._-]{1,254}")) {
                    out.write(0);
                    continue;
                }
                InetAddress[] addresses;
                try {
                    addresses = InetAddress.getAllByName(host);
                } catch (UnknownHostException missing) {
                    out.write(0);
                    continue;
                }
                int count = Math.min(16, addresses.length);
                ByteArrayOutputStream answer = new ByteArrayOutputStream();
                answer.write(count);
                for (int i = 0; i < count; i++) {
                    byte[] address = addresses[i].getAddress();
                    answer.write(address.length);
                    answer.write(address);
                }
                answer.writeTo(out);
            } catch (IOException ignored) {
                // A failed or cancelled request must not stop subsequent lookups.
            }
        }
    }

    @Override
    public void close() throws IOException {
        server.close();
    }
}
