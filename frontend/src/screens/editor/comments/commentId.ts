/**
 * A new comment's id: a random UUID in lower case, which is what the API takes.
 *
 * Not from `crypto.randomUUID`, which a page served over plain HTTP from another machine does not have.
 */
export function newCommentId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  // The version and variant bits that make it a version 4 UUID.
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
