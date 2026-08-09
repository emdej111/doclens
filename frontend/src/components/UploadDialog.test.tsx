import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { UploadDialog } from "./UploadDialog";

const upload = vi.fn();
vi.mock("@/lib/documents-store", () => ({ useDocuments: () => ({ upload }) }));

describe("UploadDialog", () => {
  beforeEach(() => {
    upload.mockReset();
  });

  it("keeps the dialog open with the reason when the upload fails, then allows a retry", async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    const onUploaded = vi.fn();
    upload.mockRejectedValueOnce(new Error("No extractable text found in this PDF."));
    upload.mockResolvedValueOnce({ document_id: "real-1" });
    render(<UploadDialog open onOpenChange={onOpenChange} onUploaded={onUploaded} />);

    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    await user.upload(input, new File(["%PDF"], "scan.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Analyse Document" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your document was not analysed");
    expect(alert).toHaveTextContent("No extractable text found in this PDF.");
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(onUploaded).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Analyse Document" }));
    expect(onUploaded).toHaveBeenCalledWith("real-1");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
