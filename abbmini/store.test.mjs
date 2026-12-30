import { test } from "node:test";
import assert from "node:assert/strict";
import { createStore } from "./store.mjs";

test("empty log readFrom(0) is []", () => {
  const store = createStore();
  assert.deepEqual(store.readFrom(0), []);
});

test("empty log readFrom() defaults to 0 and is []", () => {
  const store = createStore();
  assert.deepEqual(store.readFrom(), []);
});

test("first append returns 1, second 2, third 3", () => {
  const store = createStore();
  assert.equal(store.append("a"), 1);
  assert.equal(store.append("b"), 2);
  assert.equal(store.append("c"), 3);
});

test("readFrom(0) returns seq 1,2,3 in order with exact entries", () => {
  const store = createStore();
  store.append("a");
  store.append("b");
  store.append("c");
  assert.deepEqual(store.readFrom(0), [
    { seq: 1, entry: "a" },
    { seq: 2, entry: "b" },
    { seq: 3, entry: "c" },
  ]);
});

test("readFrom() defaults to 0 and returns all entries", () => {
  const store = createStore();
  store.append("x");
  store.append("y");
  assert.deepEqual(store.readFrom(), [
    { seq: 1, entry: "x" },
    { seq: 2, entry: "y" },
  ]);
});

test("readFrom(1) returns only seq 2,3 (strictly after, no skip of 2)", () => {
  const store = createStore();
  store.append("a");
  store.append("b");
  store.append("c");
  assert.deepEqual(store.readFrom(1), [
    { seq: 2, entry: "b" },
    { seq: 3, entry: "c" },
  ]);
});

test("readFrom(3) and readFrom(99) return []", () => {
  const store = createStore();
  store.append("a");
  store.append("b");
  store.append("c");
  assert.deepEqual(store.readFrom(3), []);
  assert.deepEqual(store.readFrom(99), []);
});

test("readFrom does not mutate or remove entries", () => {
  const store = createStore();
  store.append("a");
  store.append("b");
  const first = store.readFrom(0);
  assert.deepEqual(first, [
    { seq: 1, entry: "a" },
    { seq: 2, entry: "b" },
  ]);
  // Second read still returns all entries
  assert.deepEqual(store.readFrom(0), [
    { seq: 1, entry: "a" },
    { seq: 2, entry: "b" },
  ]);
  // Mutating returned array does not affect store
  first.push({ seq: 99, entry: "injected" });
  assert.deepEqual(store.readFrom(0), [
    { seq: 1, entry: "a" },
    { seq: 2, entry: "b" },
  ]);
});

test("entries with object values are preserved exactly", () => {
  const store = createStore();
  const e1 = { title: "task 1" };
  const e2 = { title: "task 2", done: false };
  store.append(e1);
  store.append(e2);
  assert.deepEqual(store.readFrom(0), [
    { seq: 1, entry: e1 },
    { seq: 2, entry: e2 },
  ]);
  assert.deepEqual(store.readFrom(1), [{ seq: 2, entry: e2 }]);
});

test("independent stores have independent sequences", () => {
  const s1 = createStore();
  const s2 = createStore();
  assert.equal(s1.append("a"), 1);
  assert.equal(s2.append("b"), 1);
  assert.equal(s1.append("c"), 2);
  assert.deepEqual(s2.readFrom(0), [{ seq: 1, entry: "b" }]);
});
