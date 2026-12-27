/** A key for one filled-in form. The server stores one result per key, however often it is sent. */
export function newKey(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`; // no secure context
  }
}
