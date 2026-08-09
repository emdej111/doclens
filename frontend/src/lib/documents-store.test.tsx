import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentsProvider, useDocuments } from "./documents-store";
import { MOCK_DOCUMENTS } from "./mock-data";

const NO_TEXT = "No extractable text found in this PDF.";
const REAL_DOC = {
  document_id: "real-1",
  filename: "real.pdf",
  num_pages: 1,
  num_chunks: 1,
  summary: "Real summary",
};
const pdf = new File(["%PDF"], "scan.pdf", { type: "application/pdf" });

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

type Handler = () => Response | Promise<Response>;
let routes: Record<string, Handler>;

async function renderStore() {
  const view = renderHook(() => useDocuments(), { wrapper: DocumentsProvider });
  await waitFor(() => expect(view.result.current.loading).toBe(false));
  return view.result;
}

describe("DocumentsProvider", () => {
  beforeEach(() => {
    routes = {
      "/api/health": () => json({ status: "ok" }),
      "/api/documents": () => json([]),
      "/api/upload": () => json(REAL_DOC),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => routes[new URL(url).pathname]!()),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("rejects a failed upload with the server's reason and stays out of demo mode", async () => {
    routes["/api/upload"] = () => json({ detail: NO_TEXT }, 422);
    const store = await renderStore();

    // The second attempt matters: the old fallback faked a summary from then on.
    for (let attempt = 0; attempt < 2; attempt++) {
      await act(async () => {
        await expect(store.current.upload(pdf, () => {})).rejects.toThrow(NO_TEXT);
      });
      expect(store.current.demoMode).toBe(false);
      expect(store.current.documents).toEqual([]);
    }
  });

  it("reports an unreachable backend instead of showing sample documents", async () => {
    routes["/api/health"] = () => Promise.reject(new TypeError("Failed to fetch"));
    const store = await renderStore();

    expect(store.current.loadError).toMatch(/couldn't get a response/i);
    expect(store.current.demoMode).toBe(false);
    expect(store.current.documents).toEqual([]);
  });

  it("reports a failed document list and recovers on retry", async () => {
    routes["/api/documents"] = () => json({ detail: "List failed" }, 500);
    const store = await renderStore();
    expect(store.current.loadError).toBe("List failed");
    expect(store.current.demoMode).toBe(false);

    routes["/api/documents"] = () => json([REAL_DOC]);
    act(() => store.current.retryLoad());
    await waitFor(() => expect(store.current.loading).toBe(false));
    expect(store.current.loadError).toBeNull();
    expect(store.current.documents).toEqual([REAL_DOC]);
  });

  it("marks an answer the backend reports as cut off", async () => {
    routes["/api/documents"] = () => json([REAL_DOC]);
    routes["/api/ask"] = () => json({ answer: "The lease", answer_cut_off: true, sources: [] });
    const store = await renderStore();
    await act(() => store.current.ask("real-1", "How long is the lease?"));

    expect(store.current.conversations["real-1"]?.at(-1)).toMatchObject({
      content: "The lease",
      cutOff: true,
    });
  });

  it("enters demo mode only on request, refuses uploads there and restores real documents on exit", async () => {
    const store = await renderStore();
    await act(async () => {
      await store.current.upload(pdf, () => {});
    });

    act(() => store.current.enterDemo());
    expect(store.current.demoMode).toBe(true);
    expect(store.current.documents).toEqual(MOCK_DOCUMENTS);

    await act(async () => {
      await expect(store.current.upload(pdf, () => {})).rejects.toThrow(/off in demo mode/);
    });
    expect(store.current.documents).toEqual(MOCK_DOCUMENTS);

    act(() => store.current.exitDemo());
    expect(store.current.demoMode).toBe(false);
    expect(store.current.documents).toEqual([REAL_DOC]);
  });
});
