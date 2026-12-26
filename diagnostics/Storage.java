package dev.hyperbionic.cost;

import android.os.Bundle;
import android.os.SystemClock;
import android.system.Os;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.file.*;
import org.json.JSONObject;

// Measure barriers on scratch files without a child process. The two-page file
// is a cost experiment only. It has no production recovery protocol.
final class Storage {
  private static int sample;
  private static Path root;
  private static RandomAccessFile slot;
  private static long barriers;

  // Cost bound for the same two barriers around a live, read-only probe.
  // Never used by the full image or for project writes.
  private static RandomAccessFile pages;
  private static Path trial;
  private static int completed;
  static void mark(Path dir, long token, int phase, int cleanup)
      throws Exception {
    if (cleanup != 0)
      throw new IllegalStateException("uncertain cleanup");
    if (pages == null) {
      Path temp = Files.createTempFile(dir, "trial-", ".tmp");
      pages = new RandomAccessFile(temp.toFile(), "rw");
      pages.write(new byte[8192]);
      pages.getFD().sync();
      // Keep a linked file for realistic metadata costs and delete after the
      // final check.
      trial = temp;
    }
    byte[] record = new byte[4096];
    ByteBuffer.wrap(record).putLong(token).putInt(phase);
    pages.seek(4096L * phase);
    pages.write(record);
    long before = System.nanoTime();
    Os.fdatasync(pages.getFD());
    Workspace.syncNs += System.nanoTime() - before;
    pages.seek(4096L * phase);
    if (pages.readLong() != token || pages.readInt() != phase)
      throw new IllegalStateException("page mismatch");
    if (phase == 1 && ++completed == 183) {
      pages.close();
      Files.delete(trial);
    }
  }

  static Bundle run(Workspace ws, Path base, String id) throws Exception {
    if (sample == 0) {
      root = Files.createTempDirectory(base, "sync-study");
      slot = new RandomAccessFile(root.resolve("pages").toFile(), "rw");
      slot.write(new byte[8192]);
      slot.getFD().sync();
    }
    int index = sample++;
    if (index > 0)
      SystemClock.sleep(500);
    boolean fileFirst = index % 2 == 0;
    long origin = SystemClock.elapsedRealtimeNanos();
    byte[] record = new byte[4096];
    long pageTime = 0, markerTime = 0;
    Workspace.syncNs = 0;
    barriers = 0;
    for (int j = 0; j < 2; ++j) {
      long t = System.nanoTime();
      if ((j == 0) == fileFirst) {
        ws.begin(root, "direct.walk");
        ws.end(root, true);
        markerTime = System.nanoTime() - t;
      } else {
        for (int phase = 0; phase < 2; phase++) {
          ByteBuffer.wrap(record).putInt(index + 1).putInt(phase);
          slot.seek(4096L * phase);
          slot.write(record);
          long before = System.nanoTime();
          Os.fdatasync(slot.getFD());
          barriers += System.nanoTime() - before;
        }
        pageTime = System.nanoTime() - t;
      }
    }
    if (Files.exists(root.resolve("active-job")))
      throw new IllegalStateException(id);
    for (int phase = 0; phase < 2; phase++) {
      slot.seek(4096L * phase);
      if (slot.readInt() != index + 1 || slot.readInt() != phase)
        throw new IllegalStateException(id);
    }
    if (index == 300) {
      slot.close();
      Files.delete(root.resolve("pages"));
      Files.delete(root);
    }
    JSONObject row = new JSONObject()
                         .put("case", id)
                         .put("ok", true)
                         .put("index", index)
                         .put("out", "verified")
                         .put("fileFirst", fileFirst)
                         .put("origin", origin)
                         .put("marker", markerTime)
                         .put("sync", Workspace.syncNs)
                         .put("pages", pageTime)
                         .put("dataSync", barriers)
                         .put("error", 0)
                         .put("cleanup", 0)
                         .put("uid", android.os.Process.myUid())
                         .put("pid", android.os.Process.myPid());
    Bundle response = new Bundle();
    response.putString("record", row.toString());
    return response;
  }
}
