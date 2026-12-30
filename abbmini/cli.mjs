import { fileURLToPath } from "node:url";
import { resolve } from "node:path";
import { createStore } from "./store.mjs";
import { createIdentity } from "./identity.mjs";
import { createClaims } from "./claims.mjs";
import { page } from "./cursor.mjs";
import { createMerge } from "./merge.mjs";

export function createBoard(boardOptions) {
  const store = createStore();
  const identity = createIdentity();
  const claims = createClaims(boardOptions ?? {});
  const merge = createMerge();
  const items = [];

  function register(name, channels) {
    return identity.register(name, channels);
  }

  function allowed(actorId, channel) {
    return identity.allowed(actorId, channel);
  }

  function post(text) {
    const provisionalSeq = items.length + 1;
    const item = { id: `item-${provisionalSeq}`, seq: provisionalSeq, text };
    const seq = store.append(item);
    if (seq !== provisionalSeq) {
      item.seq = seq;
      item.id = `item-${seq}`;
    }
    items.push(item);
    return item;
  }

  function list(after, n) {
    return page(items, after, n);
  }

  function claim(itemId, actorId, ttlMs) {
    return claims.claim(itemId, actorId, ttlMs);
  }

  function renew(itemId, fence, ttlMs) {
    return claims.renew(itemId, fence, ttlMs);
  }

  function done(itemId, fence, verdict = "done") {
    claims.done(itemId, fence);
    return merge.submit(itemId, verdict);
  }

  function submit(itemId, verdict) {
    return merge.submit(itemId, verdict);
  }

  function get(itemId) {
    return merge.get(itemId);
  }

  function log(cursor) {
    return store.readFrom(cursor);
  }

  return { register, allowed, post, list, claim, renew, done, submit, get, log };
}

function printJson(value) {
  console.log(JSON.stringify(value));
}

function printErrorAndExit(message) {
  console.log(JSON.stringify({ ok: false, error: message }));
  process.exit(1);
}

function runCli(argv) {
  const [cmd, ...args] = argv;
  const board = createBoard();
  try {
    switch (cmd) {
      case "open": {
        printJson({ ok: true });
        break;
      }
      case "post": {
        const text = args.join(" ");
        printJson(board.post(text));
        break;
      }
      case "claim": {
        const [itemId, actorId, ttlRaw] = args;
        if (itemId === undefined || actorId === undefined) {
          printErrorAndExit("usage: claim <itemId> <actorId> [ttlMs]");
        }
        const ttlMs = ttlRaw !== undefined ? Number(ttlRaw) : 60000;
        printJson(board.claim(itemId, actorId, ttlMs));
        break;
      }
      case "done": {
        const [itemId, fenceRaw, verdict] = args;
        if (itemId === undefined || fenceRaw === undefined) {
          printErrorAndExit("usage: done <itemId> <fence> [verdict]");
        }
        const fence = Number(fenceRaw);
        printJson(
          verdict !== undefined
            ? board.done(itemId, fence, verdict)
            : board.done(itemId, fence),
        );
        break;
      }
      default: {
        printErrorAndExit(`unknown command: ${cmd ?? ""}`);
      }
    }
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.log(JSON.stringify({ ok: false, error: message }));
    process.exit(1);
  }
}

const isDirectRun =
  process.argv[1] !== undefined &&
  fileURLToPath(import.meta.url) === resolve(process.argv[1]);

if (isDirectRun) {
  runCli(process.argv.slice(2));
}
