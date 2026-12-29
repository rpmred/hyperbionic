package dev.hyperbionic;

import dev.hyperbionic.lab.CanonicalJson;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;

/** Runs in ART as a shell test on the phone. No APK, port forwarding or host-side job controller. */
public final class PhoneCheck {
    private static Linux linux;
    private static final String PROJECT = "phonecheck";

    private static void require(boolean ok, String detail) {
        if (!ok) throw new AssertionError(detail);
    }

    private static String field(String data, String name) throws IOException {
        Matcher match = Pattern.compile("\\b" + name + "=([a-f0-9]+)").matcher(data);
        if (!match.find()) throw new IOException("start the installed Hyperbionic worker first");
        return match.group(1);
    }

    private static Linux connect(String pkg) throws Exception {
        Process process = new ProcessBuilder("content", "call", "--uri", "content://" + pkg + ".work",
                "--method", "endpoint").start();
        String data = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        require(process.waitFor() == 0, "discovery");
        return new Linux(Integer.parseInt(field(data, "port")), field(data, "token"), "sdk_check");
    }

    private static String done(String job) throws Exception {
        Map<String, Object> status = linux.await(job, 240_000);
        String output = linux.log(job, 0).utf8();
        require("done".equals(status.get("state")), status.get("state") + " " + output);
        return output;
    }

    private static byte[] ping(int port, byte[] payload) throws Exception {
        HttpURLConnection conn = (HttpURLConnection)new URL("http://127.0.0.1:" + port + "/ping")
                .openConnection(Proxy.NO_PROXY);
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setReadTimeout(10000);
            conn.setConnectTimeout(5000);
            conn.setDoOutput(true);
            conn.setFixedLengthStreamingMode(payload.length);
            try (OutputStream out = conn.getOutputStream()) { out.write(payload); }
            require(conn.getResponseCode() == 200, "HTTP");
            byte[] data = conn.getInputStream().readAllBytes();
            require(data.length == payload.length + 28, "response length");
            require(!Arrays.equals(payload, Arrays.copyOfRange(data, 12, 12 + payload.length)), "plaintext");
            return Arrays.copyOf(data, 12);
        } finally {
            conn.disconnect();
        }
    }

    private static void server() throws Exception {
        String job = linux.submit(Linux.newJobId(), PROJECT, List.of("node", "server.cjs"), 90);
        try {
            String ready = "";
            for (int i = 0; i < 100 && !ready.contains("\n"); i++) {
                Thread.sleep(100);
                ready = linux.log(job, 0).utf8();
            }
            Map<String, Object> info = CanonicalJson.parseObject(ready.trim());
            int port = ((Number)info.get("port")).intValue();
            Set<String> nonces = new HashSet<>();
            for (int size : new int[]{1024, 65536, 1048576}) {
                byte[] payload = new byte[size];
                Arrays.fill(payload, (byte)42);
                require(nonces.add(Arrays.toString(ping(port, payload))), "duplicate IV");
            }
            System.out.println("Node " + info.get("node") + " served 3 encrypted HTTP replies (1115136 input bytes)");
        } finally {
            linux.cancel(job);
        }
        require("cancelled".equals(linux.await(job, 30000).get("state")), "cancel");
        System.out.println("cancelled live server");
    }

    public static void main(String[] args) throws Exception {
        Path dir = Path.of(args[0]);
        linux = connect(args[1]);
        List<List<String>> plan = List.of(
            List.of("node", "-e", "require('fs').writeFileSync(process.env.HB_BUILD+'/answer', '42')"),
            List.of("sh", "-ec", "sleep 1; cat \"$HB_BUILD/answer\""));
        Path saved = dir.resolve("job");
        if (args[4].equals("start")) {
            System.out.println("worker image " + linux.health().get("image"));
            Map<String, byte[]> source = new HashMap<>();
            for (String file : List.of("server.cjs", "codex.cjs", "package.json", "package-lock.json"))
                source.put(file, Files.readAllBytes(dir.resolve(file)));
            done(linux.importProject(Linux.newJobId(), PROJECT, source));
            System.out.println("source imported");
            String job = Linux.newJobId();
            Files.writeString(saved, job);
            linux.plan(job, PROJECT, plan, 60);
            System.out.println("client exited after submitting plan, pid " + Files.readString(Path.of("/proc/self/stat")).split(" ", 2)[0]);
            return;
        }
        String job = Files.readString(saved);
        System.out.println("new client pid " + Files.readString(Path.of("/proc/self/stat")).split(" ", 2)[0]);
        require(linux.jobs().contains(job), "job missing after reconnect");
        require(done(job).equals("42"), "command output");
        if (args.length > 3 && args[3].equals("legacy")) {
            System.out.println("legacy worker, skipping HTTP replay checks");
        } else {
            linux.plan(job, PROJECT, plan, 60);
            require(done(job).equals("42"), "duplicate job");
            try {
                linux.exec(job, PROJECT, List.of("false"), 60);
                throw new AssertionError("ID reused for different command");
            } catch (IOException expected) {
                require(expected.getMessage().contains("409"), "unexpected conflict " + expected);
            }
            System.out.println("checked HTTP replay and rejected ID reuse");
        }
        String artifact = linux.exportFile(Linux.newJobId(), PROJECT, "answer");
        done(artifact);
        require(Arrays.equals(linux.artifact(artifact), new byte[]{52, 50}), "artifact");
        System.out.println("reconnected, completed 2 stages, verified artifact");
        String literal = "literal $(pwd) & spaces";
        String check = linux.execAt(Linux.newJobId(), PROJECT, "/tmp", Map.of("VALUE", literal),
                List.of("node", "-e", "process.stdout.write(process.cwd()+' '+process.env.VALUE)"), 30);
        require(done(check).equals("/tmp " + literal), "guest directory or environment changed");
        System.out.println("verified guest directory and literal environment value");
        server();
        String failed = linux.exec(Linux.newJobId(), PROJECT, List.of("sh", "-c", "echo failure >&2; exit 23"), 10);
        Map<String, Object> status = linux.await(failed, 30000);
        require("failed".equals(status.get("state")) && ((Number)status.get("exit")).intValue() == 23
                && linux.log(failed, 0).utf8().contains("failure"), "failed job");
        try (Terminal tty = linux.terminal(PROJECT, List.of("sh", "-c", "read x; echo PTY-$x"), 20)) {
            tty.resize(88, 30);
            tty.write("input\n".getBytes(StandardCharsets.UTF_8));
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            for (byte[] chunk; (chunk = tty.read()) != null;) out.write(chunk);
            require(tty.exitCode() == 0 && tty.signal() == 0 && out.toString("UTF-8").contains("PTY-input"), "PTY");
        }
        System.out.println("observed stderr, exit 23 and interactive PTY input/output");
        if (args.length > 2 && args[2].equals("codex")) {
            String text = done(linux.submit(Linux.newJobId(), PROJECT, List.of("sh", "-ec",
                    "npm ci --ignore-scripts --no-fund --no-audit --fetch-retries=1; "
                    + "node_modules/.bin/codex --version; node_modules/.bin/codex exec --help"), 180));
            require(text.contains("0.180.0") && text.contains("codex exec"), "Codex CLI");
            System.out.println("installed pinned Codex 0.180.0 and ran its exec help");
            String edit = done(linux.submit(Linux.newJobId(), PROJECT, List.of("node", "codex.cjs"), 90));
            require(edit.contains("verified scripted CLI edit"), "CLI edit");
            System.out.println("Codex edited a failing fixture using scripted local responses, independent test passed");
        }
        linux.stop();
        System.out.println("PASS");
    }
}
