/**
 * Cursor paging over an ordered array of items with numeric `seq`.
 *
 * @param {Array<{seq: number}>} items - Ordered items; not mutated.
 * @param {number|null|undefined} after - Cursor; 0, null, or undefined means from the start.
 * @param {number|undefined} n - Max items to return; undefined means all remaining.
 * @returns {Array} Contiguous run starting at the first item with seq > after.
 */
export function page(items, after, n) {
  if (!Array.isArray(items) || items.length === 0) {
    return [];
  }

  const hasCursor = after !== null && after !== undefined && after !== 0;

  let start = 0;
  if (hasCursor) {
    start = items.findIndex((item) => item.seq > after);
    if (start === -1) {
      return [];
    }
  }

  if (n === undefined) {
    return items.slice(start);
  }

  // Guard against negative / non-finite limits: treat as empty / all respectively handled above.
  const limit = Math.max(0, Math.floor(n));
  return items.slice(start, start + limit);
}

export default page;
