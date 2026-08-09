import { afterEach, describe, expect, it, vi } from "vitest";
import { formatBytes, MAX_FILE_BYTES, pingBackend, uploadDocument, validatePdf } from "./api";

function makeFile(name: string, sizeBytes: number, type = "application/pdf"): File {
  const blob = new Blob([new Uint8Array(sizeBytes)], { type });
  return new File([blob], name, { type });
}

describe("validatePdf", () => {
  it("accepts a valid PDF under the size limit", () => {
    const file = makeFile("document.pdf", 1024, "application/pdf");
    expect(validatePdf(file)).toBeNull();
  });

  it("rejects a non-PDF file by MIME type and extension", () => {
    const file = makeFile("notes.txt", 1024, "text/plain");
    expect(validatePdf(file)).toBe("Only PDF files are supported.");
  });

  it("accepts a file with .pdf extension even if the MIME type is generic", () => {
    // Some browsers/OSes report an empty or generic MIME type for PDFs.
    const file = makeFile("scan.pdf", 1024, "");
    expect(validatePdf(file)).toBeNull();
  });

  it("rejects a file larger than the 10MB limit", () => {
    const file = makeFile("big.pdf", MAX_FILE_BYTES + 1, "application/pdf");
    expect(validatePdf(file)).toBe("File exceeds the 10MB limit.");
  });

  it("accepts a file exactly at the size limit", () => {
    const file = makeFile("exact.pdf", MAX_FILE_BYTES, "application/pdf");
    expect(validatePdf(file)).toBeNull();
  });
});

describe("pingBackend", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("waits a full minute so a sleeping backend has time to wake up", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}")));
    await expect(pingBackend()).resolves.toBe(true);
    expect(timeout).toHaveBeenCalledWith(60000);
  });

  it("reports the backend as offline when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("timeout")));
    await expect(pingBackend()).resolves.toBe(false);
  });
});

describe("uploadDocument", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("says the server was too slow when the request times out", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("", "TimeoutError")));
    await expect(uploadDocument(makeFile("a.pdf", 1))).rejects.toThrow(/within 90 seconds/);
  });
});

describe("formatBytes", () => {
  it("returns an em dash for undefined or zero input", () => {
    expect(formatBytes(undefined)).toBe("—");
    expect(formatBytes(0)).toBe("—");
  });

  it("formats sizes under 1MB in KB", () => {
    expect(formatBytes(500 * 1024)).toBe("500 KB");
  });

  it("formats sizes at or above 1MB in MB with one decimal", () => {
    expect(formatBytes(1.5 * 1024 * 1024)).toBe("1.5 MB");
  });
});
