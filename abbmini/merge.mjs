export function createMerge() {
  const records = new Map();

  return {
    submit(itemId, verdict) {
      if (records.has(itemId)) {
        return records.get(itemId);
      }
      const record = { itemId, verdict };
      records.set(itemId, record);
      return record;
    },
    get(itemId) {
      return records.get(itemId);
    },
    has(itemId) {
      return records.has(itemId);
    },
  };
}
