import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { DocumentRecord } from "@/lib/api";
import { DocumentNotices } from "./DocumentNotices";

const doc: DocumentRecord = {
  document_id: "real-1",
  filename: "real.pdf",
  num_pages: 9,
  num_chunks: 4,
  summary: "Summary",
  pages_without_text: [],
};

describe("DocumentNotices", () => {
  it("names the pages that could not be read", () => {
    render(<DocumentNotices document={{ ...doc, pages_without_text: [2, 3, 4, 7] }} />);
    expect(screen.getByRole("note")).toHaveTextContent("4 of 9 pages could not be read: 2–4, 7.");
  });

  it("says when the summary was cut off", () => {
    render(<DocumentNotices document={{ ...doc, summary_cut_off: true }} />);
    expect(screen.getByRole("note")).toHaveTextContent("The summary reached its length limit");
  });

  it("shows nothing when the whole document was read", () => {
    render(<DocumentNotices document={doc} />);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});
