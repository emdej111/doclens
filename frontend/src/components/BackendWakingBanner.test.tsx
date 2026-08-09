import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BackendWakingBanner, WAKING_NOTICE_DELAY_MS } from "./BackendWakingBanner";

describe("BackendWakingBanner", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("stays hidden while a fast backend could still answer", () => {
    render(<BackendWakingBanner />);
    act(() => vi.advanceTimersByTime(WAKING_NOTICE_DELAY_MS - 1));
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("explains the wait once the backend is slow to answer", () => {
    render(<BackendWakingBanner />);
    act(() => vi.advanceTimersByTime(WAKING_NOTICE_DELAY_MS));
    expect(screen.getByRole("status")).toHaveTextContent(/waking up the server/i);
    expect(screen.getByRole("status")).toHaveTextContent(/up to a minute/i);
  });
});
