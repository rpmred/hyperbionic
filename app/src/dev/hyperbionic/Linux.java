package dev.hyperbionic;

import dev.hyperbionic.lab.CanonicalJson;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import static dev.hyperbionic.JobArchive.*;

/**
 * Blocking, thread-safe handle for one local worker session. Keep job IDs across reconnects.
 * Call on background threads. One session runs one queued command at a time.
 */
public final class Linux {
    private final int port;
    private final String token, session;

    Linux(int port, String token, String session) {
        if (port < 1 || port > 65535 || token == null || !token.matches("[a-f0-9]{64}"))
            throw new IllegalArgumentException("invalid worker endpoint");
        if (session.length() > 32) throw new IllegalArgumentException("session too long");
        this.port = port;
        this.token = token;
        this.session = session.isEmpty() ? "" : id(session);
    }

    private Loopback request(String path, byte[] payload) throws IOException {
        if (!session.isEmpty()) path += (path.contains("?") ? "&" : "?") + "session=" + session;
        return new Loopback(port, token, path, payload);
    }

    private Map<String, Object> json(String path, byte[] payload) throws IOException {
        try (Loopback response = request(path, payload)) {
            return CanonicalJson.parseObject(new String(response.body(4 << 20), StandardCharsets.UTF_8));
        }
    }

    public Map<String, Object> health() throws IOException { return json("health", null); }

    public static String newJobId() { return UUID.randomUUID().toString(); }

    private static List<String> command(List<String> argv) {
        List<String> copy = List.copyOf(argv);
        if (copy.isEmpty() || copy.size() > 120 || copy.get(0).isEmpty()
                || copy.stream().anyMatch(a -> a.indexOf('\0') >= 0))
            throw new IllegalArgumentException("invalid argument vector");
        return copy;
    }

    private String enqueue(String job, int seconds, Map<String, Object> spec,
                           Map<String, byte[]> source) throws IOException {
        if (seconds < 1 || seconds > 86400) throw new IllegalArgumentException("timeout in seconds");
        String path = "jobs/" + id(job) + "?seconds=" + seconds;
        byte[] zip = encode(CanonicalJson.encodeBytes(spec), source);
        if (!job.equals(json(path + "&sha=" + sha256(zip), zip).get("id")))
            throw new IOException("wrong job acknowledgement");
        return job;
    }

    /** Execute in /work. The project selects the persistent home and HB_BUILD directories. */
    public String exec(String job, String project, List<String> argv, int seconds) throws IOException {
        return enqueue(job, seconds, Map.of("action", "exec", "project", id(project),
                "argv", command(argv)), Map.of());
    }

    /** Select a guest directory and environment without interpolating caller data into shell code. */
    public String execAt(String job, String project, String directory, Map<String, String> environment,
                         List<String> argv, int seconds) throws IOException {
        if (!directory.startsWith("/")) throw new IllegalArgumentException("absolute guest directory required");
        List<String> args = new ArrayList<>(List.of("/bin/sh", "-ec",
                "cd \"$1\" && shift && exec /usr/bin/env -- \"$@\"", "hb", directory));
        for (Map.Entry<String, String> entry : new TreeMap<>(environment).entrySet()) {
            if (!entry.getKey().matches("[A-Za-z_][A-Za-z_0-9]*"))
                throw new IllegalArgumentException("invalid environment name");
            args.add(entry.getKey() + "=" + Objects.requireNonNull(entry.getValue()));
        }
        args.addAll(command(argv));
        return exec(job, project, args, seconds);
    }

    /** Import a source snapshot. Wait for success before running commands against that revision. */
    public String importProject(String job, String project, Map<String, byte[]> files) throws IOException {
        if (files.isEmpty()) throw new IllegalArgumentException("empty project");
        return enqueue(job, 600, Map.of("action", "import", "project", id(project)), files);
    }

    /** Run in the current imported source directory. No shell expansion. */
    public String submit(String job, String project, List<String> argv, int seconds) throws IOException {
        return enqueue(job, seconds, Map.of("action", "run", "project", id(project),
                "argv", command(argv)), Map.of());
    }

    /** Recovery skips completed stages. An interrupted stage can repeat its external effects. */
    public String plan(String job, String project, List<List<String>> commands, int seconds)
            throws IOException {
        if (commands.isEmpty() || commands.size() > 256)
            throw new IllegalArgumentException("expected 1 to 256 stages");
        List<Map<String, Object>> stages = new ArrayList<>();
        for (List<String> cmd : commands)
            stages.add(Map.of("name", "step" + (stages.size() + 1), "argv", command(cmd)));
        return enqueue(job, seconds, Map.of("action", "plan", "project", id(project),
                "stages", stages), Map.of());
    }

    /** Queue an export from HB_BUILD. Call artifact after it finishes. */
    public String exportFile(String job, String project, String file) throws IOException {
        return enqueue(job, 600, Map.of("action", "export", "project", id(project),
                "file", relative(file)), Map.of());
    }

    public byte[] artifact(String job) throws IOException {
        try (Loopback response = request("jobs/" + id(job) + "/artifact", null)) {
            byte[] data = response.body(16 << 20);
            if (!sha256(data).equals(response.header("X-Artifact-Sha256")))
                throw new IOException("artifact digest mismatch");
            return data;
        }
    }

    public List<String> jobs() throws IOException {
        List<String> ids = new ArrayList<>();
        for (Object item : (List<?>)json("jobs", null).get("jobs")) ids.add(id((String)item));
        return ids;
    }

    public Map<String, Object> status(String job) throws IOException {
        return json("jobs/" + id(job) + "/status", null);
    }

    /** The wait budget controls polling only. Timing out does not cancel the job. */
    public Map<String, Object> await(String job, long waitMillis)
            throws IOException, InterruptedException, TimeoutException {
        if (waitMillis < 0) throw new IllegalArgumentException("negative wait");
        long start = System.nanoTime();
        long delay = 50;
        while (true) {
            Map<String, Object> row = status(job);
            String state = (String)row.get("state");
            if (!"queued".equals(state) && !"running".equals(state)) return row;
            long left = waitMillis - TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start);
            if (left <= 0) throw new TimeoutException(job);
            Thread.sleep(Math.min(left, delay));
            delay = Math.min(1000, delay * 2);
        }
    }

    public static final class Log {
        public final long offset;
        public final byte[] bytes;
        Log(long offset, byte[] bytes) { this.offset = offset; this.bytes = bytes; }
        public long next() { return offset + bytes.length; }
        public String utf8() { return new String(bytes, StandardCharsets.UTF_8); }
    }

    /** offset may jump forward if old log segments rotated out. */
    public Log log(String job, long offset) throws IOException {
        if (offset < 0) throw new IllegalArgumentException("negative offset");
        try (Loopback r = request("jobs/" + id(job) + "/log?offset=" + offset, null)) {
            return new Log(Long.parseLong(r.header("X-Log-Start")), r.body(2 << 20));
        }
    }

    public void cancel(String job) throws IOException {
        json("jobs/" + id(job) + "/cancel", new byte[0]);
    }

    public Terminal terminal(String project, List<String> argv, int seconds) throws IOException {
        if (seconds < 1 || seconds > 86400) throw new IllegalArgumentException("timeout in seconds");
        return new Terminal(request("pty", CanonicalJson.encodeBytes(Map.of("project", id(project),
                "argv", command(argv), "timeout", seconds))));
    }

    /** Stop only an idle session. Closing the UI does not require this. */
    public void stop() throws IOException { json("stop", new byte[0]); }
}
