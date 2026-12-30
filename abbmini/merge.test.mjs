import { test } from "node:test";
import assert from "node:assert/strict";
import { createMerge } from "./merge.mjs";

test("first submit returns its verdict", () => {
  const merge = createMerge();
  const result = merge.submit("item-1", "approve");
  assert.deepEqual(result, { itemId: "item-1", verdict: "approve" });
  assert.deepEqual(merge.get("item-1"), { itemId: "item-1", verdict: "approve" });
  assert.equal(merge.has("item-1"), true);
});

test("second submit with a different verdict returns the first verdict and get() still shows the first", () => {
  const merge = createMerge();
  merge.submit("item-1", "approve");
  const second = merge.submit("item-1", "reject");
  assert.deepEqual(second, { itemId: "item-1", verdict: "approve" });
  assert.deepEqual(merge.get("item-1"), { itemId: "item-1", verdict: "approve" });
});

test("repeat with the same verdict also returns the first", () => {
  const merge = createMerge();
  const first = merge.submit("item-1", "approve");
  const repeat = merge.submit("item-1", "approve");
  assert.deepEqual(repeat, { itemId: "item-1", verdict: "approve" });
  assert.deepEqual(repeat, first);
  assert.deepEqual(merge.get("item-1"), { itemId: "item-1", verdict: "approve" });
});

test("unknown item get is undefined and has is false", () => {
  const merge = createMerge();
  assert.equal(merge.get("unknown"), undefined);
  assert.equal(merge.has("unknown"), false);
});

test("two itemIds do not interfere", () => {
  const merge = createMerge();
  merge.submit("item-1", "approve");
  merge.submit("item-2", "reject");
  assert.deepEqual(merge.get("item-1"), { itemId: "item-1", verdict: "approve" });
  assert.deepEqual(merge.get("item-2"), { itemId: "item-2", verdict: "reject" });
  // Idempotency is per-itemId
  assert.deepEqual(merge.submit("item-2", "approve"), { itemId: "item-2", verdict: "reject" });
  assert.deepEqual(merge.get("item-1"), { itemId: "item-1", verdict: "approve" });
  assert.equal(merge.has("item-1"), true);
  assert.equal(merge.has("item-2"), true);
  assert.equal(merge.has("item-3"), false);
});
