export function createClaims(options = {}) {
  const now = options.now ?? Date.now;
  let nextFence = 1;
  const claims = new Map(); // itemId -> { fence, itemId, actorId, expiresAt, ttlMs }

  function claim(itemId, actorId, ttlMs) {
    const existing = claims.get(itemId);
    if (existing) {
      if (now() < existing.expiresAt) {
        throw new Error(`item already claimed: ${String(itemId)}`);
      }
      // expired: fall through to replace
    }
    const fence = nextFence++;
    const expiresAt = now() + ttlMs;
    const record = { fence, itemId, actorId, expiresAt, ttlMs };
    claims.set(itemId, record);
    return { fence, itemId, actorId, expiresAt };
  }

  function renew(itemId, fence, ttlMs) {
    const existing = claims.get(itemId);
    if (!existing) {
      throw new Error(`unknown item: ${String(itemId)}`);
    }
    if (existing.fence !== fence) {
      throw new Error(`stale fence for item: ${String(itemId)}`);
    }
    if (now() >= existing.expiresAt) {
      throw new Error(`claim expired for item: ${String(itemId)}`);
    }
    const effectiveTtl = ttlMs ?? existing.ttlMs;
    const expiresAt = now() + effectiveTtl;
    existing.expiresAt = expiresAt;
    // Keep original ttl semantics: if a new ttl is supplied, it becomes
    // the stored ttl for subsequent default renewals.
    if (ttlMs != null) {
      existing.ttlMs = ttlMs;
    }
    return { fence: existing.fence, itemId, expiresAt };
  }

  function done(itemId, fence) {
    const existing = claims.get(itemId);
    if (!existing) {
      throw new Error(`unknown item: ${String(itemId)}`);
    }
    if (existing.fence !== fence) {
      throw new Error(`stale fence for item: ${String(itemId)}`);
    }
    if (now() >= existing.expiresAt) {
      throw new Error(`claim expired for item: ${String(itemId)}`);
    }
    claims.delete(itemId);
    return true;
  }

  return { claim, renew, done };
}
