const STORAGE_KEY = "doclens-session-id";

let sessionId: string | null = null;

/**
 * Random ID that tells the backend which documents belong to this browser.
 *
 * It is not a login: anyone who learns the ID can use it, so never log it or put it in a URL.
 */
export function getSessionId(): string {
  sessionId ??= loadOrCreate();
  return sessionId;
}

function loadOrCreate(): string {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) return stored;
    const created = crypto.randomUUID();
    localStorage.setItem(STORAGE_KEY, created);
    return created;
  } catch {
    // Storage is blocked: the app still works, but the ID lasts only until the page is reloaded.
    return crypto.randomUUID();
  }
}
