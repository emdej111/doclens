import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Loads fresh modules, as a page load would. */
async function loadPage() {
  vi.resetModules();
  const [{ getSessionId }, api] = await Promise.all([import("./session"), import("./api")]);
  return { getSessionId, api };
}

describe("session ID", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("is a random UUID that survives a page reload", async () => {
    const first = (await loadPage()).getSessionId();
    expect(first).toMatch(UUID_V4);
    expect((await loadPage()).getSessionId()).toBe(first);
  });

  it("differs between browsers", async () => {
    const first = (await loadPage()).getSessionId();
    localStorage.clear();
    expect((await loadPage()).getSessionId()).not.toBe(first);
  });

  it("stays the same within a page when storage is blocked", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("", "SecurityError");
    });
    const { getSessionId } = await loadPage();
    expect(getSessionId()).toMatch(UUID_V4);
    expect(getSessionId()).toBe(getSessionId());
  });

  it("is sent with every document request, in a header and not in the URL", async () => {
    const fetchMock = vi.fn(async (_url: string, _init: RequestInit) => new Response("{}"));
    vi.stubGlobal("fetch", fetchMock);
    const { getSessionId, api } = await loadPage();

    await api.listDocuments();
    await api.uploadDocument(new File(["%PDF"], "a.pdf"));
    await api.askQuestion({ document_id: "a", question: "Q?" });
    await api.deleteDocument("a");

    expect(fetchMock).toHaveBeenCalledTimes(4);
    for (const [url, init] of fetchMock.mock.calls) {
      expect(new Headers(init.headers).get("X-Session-ID")).toBe(getSessionId());
      expect(url).not.toContain(getSessionId());
    }
  });
});
