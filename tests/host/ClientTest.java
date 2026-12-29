package dev.hyperbionic;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.*;

public final class ClientTest {
    private static void invalid(Runnable f) {
        try {
            f.run();
            throw new AssertionError("accepted invalid request");
        } catch (IllegalArgumentException expected) {}
    }

    private static void roundTrip(ServerSocket server) throws Exception {
        try (Socket client = server.accept()) {
            client.setSoTimeout(3000);
            BufferedReader reader = new BufferedReader(new InputStreamReader(client.getInputStream()));
            String line = reader.readLine();
            assert line.equals("GET /v1/jobs/test/log?offset=3&session=private HTTP/1.1") : line;
            boolean auth = false;
            while (!(line = reader.readLine()).isEmpty()) {
                auth |= line.equals("Authorization: Bearer " + "a".repeat(64));
            }
            assert auth;
            client.getOutputStream().write(("HTTP/1.1 200 OK\r\ncontent-length: 4\r\n"
                    + "X-Log-Start: 55\r\n\r\ntest").getBytes(StandardCharsets.US_ASCII));
        }
    }

    public static void main(String[] args) throws Exception {
        for (String bad : List.of("", "../x", "/tmp/file", "a/..", "./t", "a//b", "c\\b", "a/../b"))
            invalid(() -> JobArchive.relative(bad));
        for (String bad : List.of("..", "X\nY", "j?id", "a/b", "-cmd"))
            invalid(() -> JobArchive.id(bad));
        byte[] request = "{}".getBytes(StandardCharsets.UTF_8);
        Map<String, byte[]> source = new LinkedHashMap<>();
        source.put("z", new byte[]{20});
        source.put("dir/a", new byte[]{10});
        byte[] first = JobArchive.encode(request, source);
        TreeMap<String, byte[]> ordered = new TreeMap<>(source);
        assert Arrays.equals(first, JobArchive.encode(request, ordered));
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(first))) {
            for (String path : List.of("request.json", "src/dir/a", "src/z")) {
                assert zip.getNextEntry().getName().equals(path);
                assert Arrays.equals(zip.readAllBytes(), path.startsWith("src/") ? source.get(path.substring(4)) : request);
            }
            assert zip.getNextEntry() == null;
        }
        try (ServerSocket server = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
            server.setSoTimeout(5000);
            FutureTask<Void> reader = new FutureTask<>(() -> { roundTrip(server); return null; });
            new Thread(reader).start();
            Linux linux = new Linux(server.getLocalPort(), "a".repeat(64), "private");
            Linux.Log log = linux.log("test", 3);
            reader.get(5, TimeUnit.SECONDS);
            assert log.offset == 55 && log.next() == 59 && log.utf8().equals("test");
        }
    }
}
