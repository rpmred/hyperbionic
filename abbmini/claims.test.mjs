import { test } from "node:test";
import assert from "node:assert/strict";
import { createClaims } from "./claims.mjs";

test("first claim fence 1", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c = claims.claim("item-1", "actor-a", 500);
  assert.equal(c.fence, 1);
  assert.equal(c.itemId, "item-1");
  assert.equal(c.actorId, "actor-a");
  assert.equal(c.expiresAt, 1500);
});

test("second claim on same item while active throws; different item succeeds", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c1 = claims.claim("item-1", "actor-a", 500);
  assert.equal(c1.fence, 1);
  assert.throws(() => claims.claim("item-1", "actor-b", 500), Error);
  const c2 = claims.claim("item-2", "actor-b", 500);
  assert.equal(c2.fence, 2);
  assert.equal(c2.itemId, "item-2");
  assert.equal(c2.actorId, "actor-b");
  assert.equal(c2.expiresAt, 1500);
});

test("renew with correct fence extends expiresAt", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c = claims.claim("item-1", "actor-a", 500);
  assert.equal(c.expiresAt, 1500);
  t = 1200;
  const r = claims.renew("item-1", c.fence, 500);
  assert.equal(r.fence, c.fence);
  assert.equal(r.itemId, "item-1");
  assert.equal(r.expiresAt, 1700);
  // renew without ttl falls back to original ttl
  t = 1300;
  const r2 = claims.renew("item-1", c.fence);
  assert.equal(r2.expiresAt, 1800);
});

test("renew/done with wrong fence throw", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c = claims.claim("item-1", "actor-a", 500);
  assert.throws(() => claims.renew("item-1", c.fence + 99, 500), Error);
  assert.throws(() => claims.done("item-1", c.fence + 99), Error);
  // unknown item also throws
  assert.throws(() => claims.renew("no-such", 1, 500), Error);
  assert.throws(() => claims.done("no-such", 1), Error);
  // correct fence still works after failed attempts
  assert.equal(claims.done("item-1", c.fence), true);
});

test("renew throws on already-expired claim", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c = claims.claim("item-1", "actor-a", 500);
  t = 1501;
  assert.throws(() => claims.renew("item-1", c.fence, 500), Error);
});

test("advancing fake now past ttl makes done throw (expired) and lets new claim succeed with larger fence; done with fresh fence succeeds and old fence is stale", () => {
  let t = 1000;
  const claims = createClaims({ now: () => t });
  const c1 = claims.claim("item-1", "actor-a", 500);
  assert.equal(c1.fence, 1);
  assert.equal(c1.expiresAt, 1500);

  t = 1501; // past ttl
  assert.throws(() => claims.done("item-1", c1.fence), Error);

  const c2 = claims.claim("item-1", "actor-b", 500);
  assert.ok(c2.fence > c1.fence);
  assert.equal(c2.fence, 2);
  assert.equal(c2.expiresAt, 2001);

  // done with fresh fence succeeds
  assert.equal(claims.done("item-1", c2.fence), true);

  // old fences are stale after done: renew/done with them throw
  assert.throws(() => claims.done("item-1", c1.fence), Error);
  assert.throws(() => claims.renew("item-1", c1.fence, 500), Error);
  assert.throws(() => claims.done("item-1", c2.fence), Error);
  assert.throws(() => claims.renew("item-1", c2.fence, 500), Error);

  // item can be claimed again with larger fence, and stale fence still throws against new claim
  const c3 = claims.claim("item-1", "actor-c", 500);
  assert.ok(c3.fence > c2.fence);
  assert.equal(c3.fence, 3);
  assert.throws(() => claims.done("item-1", c2.fence), Error);
  assert.throws(() => claims.renew("item-1", c2.fence, 500), Error);
  assert.throws(() => claims.done("item-1", c1.fence), Error);
  assert.equal(claims.done("item-1", c3.fence), true);
});

test("default now defaults to Date.now", () => {
  const claims = createClaims();
  const before = Date.now();
  const c = claims.claim("item-x", "actor-a", 10000);
  const after = Date.now();
  assert.equal(c.fence, 1);
  assert.ok(c.expiresAt >= before + 10000);
  assert.ok(c.expiresAt <= after + 10000);
  assert.equal(claims.done("item-x", c.fence), true);
});
