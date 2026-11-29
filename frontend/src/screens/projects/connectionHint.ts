/** Whether a person has dismissed the notice about the model connection; it is kept in this browser, once for each person. */
const KEY_PREFIX = 'groundscribe:connection-hint:';

export function connectionHintDismissed(userId: string): boolean {
  try {
    return localStorage.getItem(`${KEY_PREFIX}${userId}`) !== null;
  } catch {
    // Storage is blocked: the notice shows again next time, which is better than never telling anyone.
    return false;
  }
}

export function dismissConnectionHint(userId: string): void {
  try {
    localStorage.setItem(`${KEY_PREFIX}${userId}`, 'dismissed');
  } catch {
    // Dismissed for as long as the page is open.
  }
}
