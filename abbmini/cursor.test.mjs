import { test } from "node:test";
import assert from "node:assert/strict";
import { page } from "./cursor.mjs";

const seqs = (arr) => arr.map((item) => item.seq);
const build = () => [1, 2, 3, 4, 5].map((seq) => ({ seq }));

test("page(items, 0, 2) is seq 1,2", () => {
  const items = build();
  assert.deepEqual(seqs(page(items, 0, 2)), [1, 2]);
});

test("page(items, 2, 2) is seq 3,4", () => {
  const items = build();
  assert.deepEqual(seqs(page(items, 2, 2)), [3, 4]);
});

test("page(items, 4, 10) is seq 5 only", () => {
  const items = build();
  assert.deepEqual(seqs(page(items, 4, 10)), [5]);
});

test("page(items, 5, 3) is []", () => {
  const items = build();
  assert.deepEqual(page(items, 5, 3), []);
});

test("page(items, 2) with no n is seq 3,4,5", () => {
  const items = build();
  assert.deepEqual(seqs(page(items, 2)), [3, 4, 5]);
});

test("chunked paging with n=2 reassembles seq 1..5 exactly", () => {
  const items = build();
  const result = [];
  let after = 0;
  for (;;) {
    const chunk = page(items, after, 2);
    if (chunk.length === 0) break;
    result.push(...chunk);
    after = chunk[chunk.length - 1].seq;
  }
  assert.deepEqual(seqs(result), [1, 2, 3, 4, 5]);
  assert.deepEqual(result, items);
});

test("after null/undefined means from the start", () => {
  const items = build();
  assert.deepEqual(seqs(page(items, null, 2)), [1, 2]);
  assert.deepEqual(seqs(page(items, undefined, 2)), [1, 2]);
  assert.deepEqual(seqs(page(items, null)), [1, 2, 3, 4, 5]);
});

test("page does not mutate items and returns [] beyond last seq", () => {
  const items = build();
  const snapshot = items.map((item) => ({ ...item }));
  page(items, 0, 2);
  page(items, 3);
  assert.deepEqual(items, snapshot);
  assert.deepEqual(page(items, 99, 3), []);
  assert.deepEqual(page([], 0, 2), []);
});
