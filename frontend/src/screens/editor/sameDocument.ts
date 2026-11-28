import type { StoredDocument } from '@/api/projects';

/** The value as JSON text with object keys in order, so that key order never makes two equal values differ. */
function canonical(value: unknown): string {
  return JSON.stringify(value, (_key, inner: unknown) => {
    if (typeof inner !== 'object' || inner === null || Array.isArray(inner)) return inner;
    return Object.fromEntries(Object.entries(inner).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
  });
}

/** Whether two documents say the same thing: equal as JSON, whatever the order of object keys. */
export function sameDocument(a: StoredDocument, b: StoredDocument): boolean {
  return canonical(a) === canonical(b);
}
