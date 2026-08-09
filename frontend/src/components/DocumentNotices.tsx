import { TriangleAlert } from "lucide-react";
import type { DocumentRecord } from "@/lib/api";

/** Collapses consecutive pages: [2, 3, 4, 7] becomes "2–4, 7". */
function formatPages(pages: number[]): string {
  const ranges: [number, number][] = [];
  for (const page of pages) {
    const last = ranges.at(-1);
    if (last && page === last[1] + 1) last[1] = page;
    else ranges.push([page, page]);
  }
  return ranges.map(([from, to]) => (from === to ? `${from}` : `${from}–${to}`)).join(", ");
}

/** Tells the user in which ways the summary is incomplete. */
export function DocumentNotices({ document }: { document: DocumentRecord }) {
  const unread = document.pages_without_text ?? [];
  const notices: string[] = [];

  if (unread.length > 0) {
    notices.push(
      `${unread.length} of ${document.num_pages} pages could not be read: ${formatPages(unread)}. ` +
        "They contain no text, so they may be scanned or blank. The summary and answers don't cover them.",
    );
  }

  if (document.summary_cut_off) {
    notices.push("The summary reached its length limit and stops before the end.");
  }

  if (notices.length === 0) return null;
  return (
    <div role="note" className="mt-4 space-y-2">
      {notices.map((notice) => (
        <p
          key={notice}
          className="border-destructive/50 text-destructive flex items-start gap-2 rounded-xl border p-3 text-sm"
        >
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <span className="min-w-0">{notice}</span>
        </p>
      ))}
    </div>
  );
}
