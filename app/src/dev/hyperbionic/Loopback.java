package dev.hyperbionic;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** One authenticated exchange with our own WorkService. No redirects, proxies or shared cookies. */
final class Loopback implements Closeable {
    private final Socket socket = new Socket(Proxy.NO_PROXY);
    private final Map<String, String> headers = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
    final DataInputStream input;
    final DataOutputStream output;

    Loopback(int port, String token, String target, byte[] payload) throws IOException {
        boolean ready = false;
        try {
            socket.connect(new InetSocketAddress("127.0.0.1", port), 5_000);
            socket.setSoTimeout(180_000);
            input = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
            output = new DataOutputStream(new BufferedOutputStream(socket.getOutputStream()));
            int length = payload == null ? 0 : payload.length;
            output.writeBytes((payload == null ? "GET " : "POST ") + "/v1/" + target
                    + " HTTP/1.1\r\nHost: 127.0.0.1:" + port + "\r\nAuthorization: Bearer " + token
                    + "\r\nContent-Length: " + length + "\r\nConnection: close\r\n\r\n");
            if (payload != null) output.write(payload);
            output.flush();
            String status = line();
            for (int i = 0; ; i++) {
                String s = line();
                if (s.isEmpty()) break;
                int colon = s.indexOf(':');
                if (i >= 32 || colon <= 0) throw new IOException("invalid worker headers");
                headers.put(s.substring(0, colon), s.substring(colon + 1).trim());
            }
            if (!status.startsWith("HTTP/1.1 200 "))
                throw new IOException(status + " " + new String(body(65536), StandardCharsets.UTF_8));
            ready = true;
        } finally {
            if (!ready) socket.close();
        }
    }

    private String line() throws IOException {
        StringBuilder s = new StringBuilder();
        while (s.length() < 8192) {
            int b = input.readUnsignedByte();
            if (b == '\n') return s.toString().trim();
            s.append((char)b);
        }
        throw new IOException("oversized worker header");
    }

    String header(String name) throws IOException {
        String value = headers.get(name);
        if (value == null) throw new IOException("missing " + name);
        return value;
    }

    void interactive() throws IOException {
        if (!header("X-Hyperbionic-Pty").equals("1")) throw new IOException("expected a terminal");
        socket.setSoTimeout(0);
    }

    byte[] body(int limit) throws IOException {
        long size = Long.parseLong(header("Content-Length"));
        if (size < 0 || size > limit) throw new IOException("worker reply too large");
        byte[] bytes = new byte[(int)size];
        input.readFully(bytes);
        return bytes;
    }

    @Override public void close() throws IOException { socket.close(); }
}
