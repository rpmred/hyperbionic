package dev.hyperbionic.cost;

import android.os.Bundle;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import org.json.JSONObject;

// Disposable fixture. No intermediate success is published. An exception leaves
// the marker in place.
final class Batch {
  static Bundle run(Workspace workspace, Path dir, String id, long token,
                    int route, String libs, String[] argv, String[] env,
                    JSONObject spec) throws Exception {
    int count = spec.getInt("count");
    boolean each = spec.getBoolean("each");
    boolean shared = route != 0 && !each;
    if ((count != 1 && count != 4 && count != 16) || !argv[1].equals("walk"))
      throw new IllegalArgumentException(id);
    RuntimeService.strategy(true);
    Workspace.syncNs = 0;
    long journal = 0;
    long start = System.nanoTime();
    if (shared)
      workspace.begin(dir, id);
    journal += System.nanoTime() - start;
    int[] status = new int[9];
    byte[] out = new byte[16384], err = new byte[16384];
    String[] config = {libs, dir.toString()};
    for (int i = 0; i < count; i++) {
      if (each) {
        start = System.nanoTime();
        workspace.begin(dir, id);
        journal += System.nanoTime() - start;
      }
      int rc = RuntimeService.execute(token, route, config, argv, env, 30000,
                                      false, status, out, err);
      if (rc != 0 || status[0] != 0 || status[1] != 0 || status[2] != 0 ||
          status[3] != 0 || status[4] != 0 || status[6] != 0 ||
          status[7] != 0 || status[8] != 0 ||
          !"files=256\n".equals(
              new String(out, 0, status[5], StandardCharsets.UTF_8)))
        throw new IllegalStateException(id + " failed at " + i);
      if (each) {
        start = System.nanoTime();
        workspace.end(dir, true);
        journal += System.nanoTime() - start;
      }
    }
    start = System.nanoTime();
    if (shared)
      workspace.end(dir, true);
    journal += System.nanoTime() - start;
    JSONObject row = new JSONObject()
                         .put("case", id)
                         .put("ok", true)
                         .put("route", route)
                         .put("out", "verified=" + count)
                         .put("err", "")
                         .put("error", 0)
                         .put("cleanup", 0)
                         .put("marker", journal)
                         .put("sync", Workspace.syncNs)
                         .put("uid", android.os.Process.myUid())
                         .put("pid", android.os.Process.myPid());
    Bundle result = new Bundle();
    result.putString("record", row.toString());
    return result;
  }
}
