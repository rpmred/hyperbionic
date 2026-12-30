import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createIdentity } from './identity.mjs';

test('register returns stable actorId for same name', () => {
  const identity = createIdentity();
  const first = identity.register('alice', ['dev', 'ops']);
  const second = identity.register('alice', ['dev', 'ops']);
  assert.equal(first, second);
});

test('allowed returns true for in-scope channel', () => {
  const identity = createIdentity();
  const id = identity.register('alice', ['dev', 'ops']);
  assert.equal(identity.allowed(id, 'dev'), true);
  assert.equal(identity.allowed(id, 'ops'), true);
});

test('allowed returns false for off-scope channel', () => {
  const identity = createIdentity();
  const id = identity.register('alice', ['dev', 'ops']);
  assert.equal(identity.allowed(id, 'billing'), false);
});

test('allowed returns false for unknown actorId', () => {
  const identity = createIdentity();
  identity.register('alice', ['dev', 'ops']);
  assert.equal(identity.allowed('actor:nobody', 'dev'), false);
});

test('different names get different ids and channels are isolated', () => {
  const identity = createIdentity();
  const aliceId = identity.register('alice', ['dev', 'ops']);
  const bobId = identity.register('bob', ['dev']);
  assert.notEqual(aliceId, bobId);
  assert.equal(identity.allowed(bobId, 'dev'), true);
  assert.equal(identity.allowed(bobId, 'ops'), false);
  assert.equal(identity.allowed(bobId, 'billing'), false);
  assert.equal(identity.allowed(aliceId, 'dev'), true);
  assert.equal(identity.allowed(aliceId, 'ops'), true);
});

test('register with no channels allows nothing', () => {
  const identity = createIdentity();
  const id = identity.register('carol');
  assert.equal(identity.allowed(id, 'dev'), false);
});

test('separate createIdentity instances are isolated', () => {
  const a = createIdentity();
  const b = createIdentity();
  const idA = a.register('alice', ['dev']);
  assert.equal(a.allowed(idA, 'dev'), true);
  assert.equal(b.allowed(idA, 'dev'), false);
});
