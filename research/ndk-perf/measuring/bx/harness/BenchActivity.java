package com.winlator;

import android.app.Activity;
import android.net.LocalSocket;
import android.net.LocalSocketAddress;
import android.os.Bundle;
import android.util.Log;
import android.view.WindowManager;

import com.winlator.widget.XServerView;
import com.winlator.xconnector.UnixSocketConfig;
import com.winlator.xenvironment.components.XServerComponent;
import com.winlator.xserver.ScreenInfo;
import com.winlator.xserver.XServer;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Random;
import java.util.zip.CRC32;

/** Measures the unchanged X server through its socket, as a client sees it. */
public final class BenchActivity extends Activity {
    static final String TAG = "GRBench";
    XServerView view;
    XServerComponent component;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        setShowWhenLocked(true); setTurnScreenOn(true);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        XServer server = new XServer(null, new ScreenInfo(1280, 720, 96));
        view = new XServerView(this, server);
        server.setRenderer(view.getRenderer());
        setContentView(view);
        String name = "/grtest/" + getPackageName() + "/" + android.os.Process.myPid();
        component = new XServerComponent(server, UnixSocketConfig.createAbstract(name));
        component.start();
        new Thread(() -> {
            try {
                if (!view.getRenderer().awaitEglContext(10000)) throw new Exception("no EGL");
                Thread.sleep(500);
                new Client(name).run(getIntent().getStringExtra("mode"));
            }
            catch (Throwable error) { Log.e(TAG, "failed", error); }
            Log.i(TAG, "done");
            runOnUiThread(this::finishAndRemoveTask);
        }).start();
    }
    @Override protected void onDestroy() { component.stop(); super.onDestroy(); System.exit(0); }

    static final class Client {
        final LocalSocket socket = new LocalSocket();
        final DataInputStream in;
        final OutputStream out;
        ByteBuffer request = ByteBuffer.allocate(300000).order(ByteOrder.LITTLE_ENDIAN);
        int base, root, visual, next;

        Client(String name) throws Exception {
            socket.connect(new LocalSocketAddress(name, LocalSocketAddress.Namespace.ABSTRACT));
            in = new DataInputStream(new java.io.BufferedInputStream(socket.getInputStream(), 1 << 16));
            out = socket.getOutputStream();
            out.write(new byte[] {'l', 0, 11, 0, 0, 0, 0, 0, 0, 0, 0, 0});
            byte[] head = new byte[8];
            in.readFully(head);
            if (head[0] != 1) throw new Exception("refused");
            byte[] rest = new byte[(ByteBuffer.wrap(head).order(ByteOrder.LITTLE_ENDIAN).getShort(6) & 0xffff) * 4];
            in.readFully(rest);
            ByteBuffer b = ByteBuffer.wrap(rest).order(ByteOrder.LITTLE_ENDIAN);
            base = b.getInt(4);
            int vendor = b.getShort(16) & 0xffff;
            int formats = b.get(21) & 0xff;
            int screen = 32 + (vendor + 3) / 4 * 4 + formats * 8;
            root = b.getInt(screen);
            visual = b.getInt(screen + 32);
            Log.i(TAG, "root depth " + b.get(screen + 38));
        }
        int id() { return base + ++next; }
        void begin(int opcode, int detail) {
            request.clear(); request.put((byte)opcode); request.put((byte)detail); request.putShort((short)0);
        }
        Client i(int v) { request.putInt(v); return this; }
        Client s(int... v) { for (int x : v) request.putShort((short)x); return this; }
        void end() throws Exception {
            while (request.position() % 4 != 0) request.put((byte)0);
            request.putShort(2, (short)(request.position() / 4));
            out.write(request.array(), 0, request.position());
        }
        byte[] reply() throws Exception {
            byte[] head = new byte[32];
            for (;;) {
                in.readFully(head);
                if (head[0] == 0) throw new Exception("X error " + head[1] + " opcode " + head[10]);
                if (head[0] == 1) break;
            }
            byte[] rest = new byte[ByteBuffer.wrap(head).order(ByteOrder.LITTLE_ENDIAN).getInt(4) * 4];
            in.readFully(rest);
            return rest;
        }
        void sync() throws Exception { begin(43, 0); end(); reply(); }
        int window(int w, int h) throws Exception {
            int id = id();
            begin(1, 0); i(id).i(root).s(0, 0, w, h, 0, 1).i(0).i(0x2).i(0xff203040); end();
            begin(8, 0); i(id); end();
            sync();
            return id;
        }
        int pixmap(int w, int h, int depth) throws Exception {
            int id = id(); begin(53, depth); i(id).i(root).s(w, h); end(); sync(); return id;
        }
        int gc(int drawable) throws Exception {
            int id = id(); begin(55, 0); i(id).i(drawable).i(0x4 | 0x8).i(0xffe0e0e0).i(0xff101010); end(); return id;
        }
        void colors(int gc, int fore, int back) throws Exception { begin(56, 0); i(gc).i(0x4 | 0x8).i(fore).i(back); end(); }
        void fill(int d, int gc, int... r) throws Exception { begin(70, 0); i(d).i(gc); s(r); end(); }
        void put(int d, int gc, int x, int y, int w, int h, int depth, byte[] pixels, int offset) throws Exception {
            begin(72, 2); i(d).i(gc).s(w, h, x, y); request.put((byte)0).put((byte)depth); s(0);
            request.put(pixels, offset, w * h * 4); end();
        }
        void copy(int a, int b, int gc, int sx, int sy, int x, int y, int w, int h) throws Exception { begin(62, 0); i(a).i(b).i(gc).s(sx, sy, x, y, w, h); end(); }
        void imageText(int d, int gc, int x, int y, String t) throws Exception { begin(76, t.length()); i(d).i(gc).s(x, y); request.put(t.getBytes("ISO-8859-1")); end(); }
        void polyText(int d, int gc, int x, int y, String t) throws Exception { begin(74, 0); i(d).i(gc).s(x, y); request.put((byte)t.length()).put((byte)0).put(t.getBytes("ISO-8859-1")); end(); }
        void points(int d, int gc, int... p) throws Exception { begin(64, 0); i(d).i(gc).s(p); end(); }
        void line(int d, int gc, int... p) throws Exception { begin(65, 0); i(d).i(gc).s(p); end(); }
        byte[] get(int d, int x, int y, int w, int h) throws Exception { begin(73, 2); i(d).s(x, y, w, h).i(-1); end(); return reply(); }

        void report(String name, long start, int count, String unit) {
            Log.i(TAG, String.format("result %s %.3f %s", name, (System.nanoTime() - start) / 1e3 / count, unit));
        }

        void run(String mode) throws Exception {
            Random random = new Random(1);
            int w = 1280, h = 720;
            int window = window(w, h), gc = gc(window);
            byte[] noise = new byte[w * 48 * 4 + 4096];
            random.nextBytes(noise);
            if ("check".equals(mode)) { check(random, noise, window, gc); return; }
            String line = "drwxr-xr-x  2 user user  4096 Dec 26 14:00 a-directory-name/  0123456789 abcdefg";
            for (int warm = 0; warm < 2; ++warm) {
                boolean last = warm == 1;
                fill(window, gc, 0, 0, w, h); sync();
                long t = System.nanoTime();
                int n = last ? 2000 : 300;
                for (int k = 0; k < n; ++k) put(window, gc, (k * 64) % 1216, (k / 19 * 64) % 640, 64, 64, 32, noise, (k % 64) * 4);
                sync(); if (last) report("put64x64", t, n, "us");
                t = System.nanoTime(); n = last ? 60 : 10;
                for (int k = 0; k < n; ++k) { for (int y = 0; y < h; y += 48) put(window, gc, 0, y, w, 48, 32, noise, (k % 64) * 4); sync(); }
                if (last) report("frame1280x720", t, n, "us");
                // A fill waits for the GL thread in both versions, so this includes every upload.
                t = System.nanoTime(); n = last ? 60 : 10;
                for (int k = 0; k < n; ++k) { for (int y = 0; y < h; y += 48) put(window, gc, 0, y, w, 48, 32, noise, (k % 64) * 4); fill(window, gc, 0, 0, 1, 1); sync(); }
                if (last) report("frameUploaded", t, n, "us");
                colors(gc, 0xffe0e0e0, 0xff101010);
                t = System.nanoTime(); n = last ? 20 : 3;
                for (int k = 0; k < n; ++k) for (int r = 0; r < 24; ++r) imageText(window, gc, 8, 20 + r * 14, line);
                sync(); if (last) report("terminal24lines", t, n, "us");
                t = System.nanoTime(); n = last ? 200 : 30;
                for (int k = 0; k < n; ++k) polyText(window, gc, 8, 400 + k % 20 * 14, "File  Edit  View");
                sync(); if (last) report("label", t, n, "us");
                int[] p = new int[400];
                for (int k = 0; k < p.length; ++k) p[k] = random.nextInt(700);
                t = System.nanoTime(); n = last ? 20 : 3;
                for (int k = 0; k < n; ++k) points(window, gc, p);
                sync(); if (last) report("200points", t, n, "us");
                // Things the change doesn't touch.
                t = System.nanoTime(); n = last ? 1000 : 100;
                for (int k = 0; k < n; ++k) fill(window, gc, k % 1000, 10, 50, 50);
                sync(); if (last) report("fill", t, n, "us");
                t = System.nanoTime(); n = last ? 1000 : 100;
                for (int k = 0; k < n; ++k) copy(window, window, gc, 0, 0, 640, k % 300, 200, 200);
                sync(); if (last) report("copy", t, n, "us");
                t = System.nanoTime(); n = last ? 1000 : 100;
                for (int k = 0; k < n; ++k) sync();
                if (last) report("roundtrip", t, n, "us");
            }
        }

        void check(Random random, byte[] noise, int window, int gc) throws Exception {
            int w = 640, h = 400;
            int pixmap = pixmap(w, h, 32);
            CRC32 crc = new CRC32();
            int[] targets = {window, pixmap};
            for (int step = 1; step <= 4000; ++step) {
                int d = targets[random.nextInt(2)], o = targets[random.nextInt(2)];
                int x = random.nextInt(w), y = random.nextInt(h), cw = 1 + random.nextInt(150), ch = 1 + random.nextInt(100);
                if (step % 7 == 0) colors(gc, 0xff000000 | random.nextInt(1 << 24), 0xff000000 | random.nextInt(1 << 24));
                switch (random.nextInt(12)) {
                    case 0: fill(d, gc, x, y, cw, ch, y, x % h, ch, cw); break;
                    case 1: case 2: case 3: case 4: put(d, gc, x, y, cw, ch, 32, noise, random.nextInt(1000) * 4); break;
                    case 5: copy(o, d, gc, x / 2, y / 2, y, x % h, cw, ch); break;
                    case 6: case 7: imageText(d, gc, x - 20, y, "Text " + step + " \u00c5g|jy"); break;
                    case 8: polyText(d, gc, x - 20, y, "Label " + step + " \u00c4q_"); break;
                    case 9: points(d, gc, x, y, y, x % h, 0, 0, x, 0); break;
                    case 10: line(d, gc, x, y, y, x % h); break;
                    default: if (random.nextInt(4) == 0) crc.update(get(d, x / 2, y / 2, cw, ch));
                }
                if (step % 97 == 0) Thread.sleep(20);
                if (step % 400 == 0) {
                    crc.update(get(window, 0, 0, w, h)); crc.update(get(pixmap, 0, 0, w, h));
                    Log.i(TAG, "check " + step + " " + Long.toHexString(crc.getValue()));
                }
            }
        }
    }
}
