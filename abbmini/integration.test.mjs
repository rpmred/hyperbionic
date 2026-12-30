import { test } from "node:test";
import assert from "node:assert/strict";
import { createBoard } from "./cli.mjs";

test("board: concurrent claims, exclusive claim, stale fence records nothing", () => {
  let t = 1_000;
  const now = () => t;
  const board = createBoard({ now });

  const alice = board.register("alice", ["items"]);
  const bob = board.register("bob", ["items"]);
  const carol = board.register("carol", ["items"]);

  assert.equal(typeof alice, "string");
  assert.notEqual(alice, bob);
  assert.notEqual(bob, carol);

  // allowed(): in-scope true, off-scope false
  assert.equal(board.allowed(alice, "items"), true);
  assert.equal(board.allowed(alice, "admin"), false);
  assert.equal(board.allowed(carol, "admin"), false);
  assert.equal(board.allowed("actor:999", "items"), false);

  const item1 = board.post("first task");
  const item2 = board.post("second task");

  assert.equal(item1.seq, 1);
  assert.equal(item2.seq, 2);
  assert.equal(item1.id, "item-1");
  assert.equal(item2.id, "item-2");
  assert.equal(item1.text, "first task");

  // list() pages over posted items in order; log() exposes the store
  assert.deepEqual(
    board.list(0).map((i) => i.id),
    ["item-1", "item-2"],
  );
  assert.deepEqual(
    board.list(0, 1).map((i) => i.id),
    ["item-1"],
  );
  assert.deepEqual(
    board.list(item1.seq).map((i) => i.id),
    ["item-2"],
  );
  assert.equal(board.log(0).length, 2);
  assert.deepEqual(
    board.log(1).map((r) => r.seq),
    [2],
  );

  // alice claims item 1 and bob claims item 2 concurrently — both succeed
  const claimA = board.claim(item1.id, alice, 10_000);
  const claimB = board.claim(item2.id, bob, 10_000);
  assert.notEqual(claimA.fence, claimB.fence);
  assert.equal(claimA.itemId, item1.id);
  assert.equal(claimB.itemId, item2.id);
  assert.equal(claimA.actorId, alice);
  assert.equal(claimB.actorId, bob);

  // carol claiming item 2 while bob holds it throws (exclusive)
  assert.throws(() => board.claim(item2.id, carol, 10_000), /already claimed/);

  // renew works for the holder and rejects a wrong fence
  const renewed = board.renew(item2.id, claimB.fence, 10_000);
  assert.equal(renewed.fence, claimB.fence);
  assert.throws(() => board.renew(item2.id, claimA.fence, 10_000), /stale fence/);

  // alice completes item 1 with her fence
  const recordA = board.done(item1.id, claimA.fence, "alice-verdict");
  assert.equal(recordA.itemId, item1.id);
  assert.equal(recordA.verdict, "alice-verdict");
  assert.equal(board.get(item1.id).verdict, "alice-verdict");

  // bob re-claims item 1 obtaining a strictly larger fence
  const claimB2 = board.claim(item1.id, bob, 10_000);
  assert.ok(
    claimB2.fence > claimA.fence,
    `re-claim fence ${claimB2.fence} should exceed original ${claimA.fence}`,
  );
  assert.equal(claimB2.actorId, bob);

  // carol calling done on item 1 with alice's original stale fence throws
  assert.throws(
    () => board.done(item1.id, claimA.fence, "carol-verdict"),
    /stale fence/,
  );

  // the stale done recorded nothing new
  assert.equal(board.get(item1.id).verdict, "alice-verdict");

  // submit()/get() delegate to merge with first-write-wins
  const first = board.submit(item2.id, "bob-verdict");
  const second = board.submit(item2.id, "other-verdict");
  assert.equal(first.verdict, "bob-verdict");
  assert.equal(second.verdict, "bob-verdict");
  assert.equal(board.get(item2.id).verdict, "bob-verdict");
  assert.equal(board.get("item-999"), undefined);

  // advancing time past expiry frees bob's item-1 claim for carol
  t += 20_000;
  const claimC = board.claim(item1.id, carol, 10_000);
  assert.ok(claimC.fence > claimB2.fence);
  assert.throws(() => board.done(item1.id, claimB2.fence, "bob-verdict"), /stale fence/);
  assert.equal(board.get(item1.id).verdict, "alice-verdict");
});
