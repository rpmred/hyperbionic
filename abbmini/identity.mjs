export function createIdentity() {
  const byName = new Map();
  const byId = new Map();
  let counter = 0;

  function register(name, channels = []) {
    const existing = byName.get(name);
    if (existing) {
      return existing.actorId;
    }
    counter += 1;
    const actorId = `actor:${counter}`;
    const channelSet = new Set(channels ?? []);
    const record = { actorId, channels: channelSet };
    byName.set(name, record);
    byId.set(actorId, record);
    return actorId;
  }

  function allowed(actorId, channel) {
    const record = byId.get(actorId);
    if (!record) {
      return false;
    }
    return record.channels.has(channel);
  }

  return { register, allowed };
}
