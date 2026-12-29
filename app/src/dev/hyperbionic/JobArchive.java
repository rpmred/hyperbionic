package dev.hyperbionic;

import java.io.*;
import java.nio.file.Path;
import java.security.*;
import java.util.*;
import java.util.zip.*;

/** Stable bytes let the service distinguish retry of the same job from ID reuse. */
final class JobArchive {
    private static final int LIMIT = 16 << 20;
    private JobArchive() {}

    static String id(String value) {
        if (value == null || !value.matches("[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}"))
            throw new IllegalArgumentException("invalid identifier");
        return value;
    }

    static String relative(String path) {
        if (path.isEmpty() || path.startsWith("/") || path.contains("\\")
                || !Path.of(path).normalize().toString().equals(path)
                || Path.of(path).startsWith(".."))
            throw new IllegalArgumentException("invalid relative file name");
        return path;
    }

    static String sha256(byte[] data) {
        try {
            StringBuilder result = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(data))
                result.append(Integer.toHexString((b & 255) | 256).substring(1));
            return result.toString();
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }

    static byte[] encode(byte[] request, Map<String, byte[]> source) throws IOException {
        if (request.length > 65536 || source.size() > 4096)
            throw new IllegalArgumentException("request exceeds client limit");
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(data)) {
            add(zip, "request.json", request);
            long total = 0;
            for (Map.Entry<String, byte[]> entry : new TreeMap<>(source).entrySet()) {
                String name = relative(entry.getKey());
                total += entry.getValue().length;
                if (total > LIMIT || name.length() > 1024)
                    throw new IllegalArgumentException("project exceeds client limit");
                add(zip, "src/" + name, entry.getValue());
            }
        }
        return data.toByteArray();
    }

    private static void add(ZipOutputStream zip, String name, byte[] bytes) throws IOException {
        ZipEntry entry = new ZipEntry(name);
        entry.setTime(0);
        zip.putNextEntry(entry);
        zip.write(bytes);
        zip.closeEntry();
    }
}
