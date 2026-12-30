export function createStore() {
  const log = [];

  return {
    append(entry) {
      const seq = log.length + 1;
      log.push({ seq, entry });
      return seq;
    },
    readFrom(cursor = 0) {
      const c = cursor ?? 0;
      const result = [];
      for (const item of log) {
        if (item.seq > c) {
          result.push({ seq: item.seq, entry: item.entry });
        }
      }
      return result;
    },
  };
}
