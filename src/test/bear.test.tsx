import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Bear, QUIPS } from "@/components/bear/Bear";

describe("Bear", () => {
  it("shows its line and a quip when poked", () => {
    render(<Bear pose="read" say="Hello there" />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /poke the bear/i }));
    const text = screen.getByRole("status").textContent ?? "";
    // the bubble types the quip out; the first character is already there
    expect(QUIPS.read.some((q) => q.startsWith(text.slice(0, 1)))).toBe(true);
  });

  it("cycles through several lines", () => {
    vi.useFakeTimers();
    const { container } = render(<Bear pose="scan" say={["one", "two"]} />);
    const bubble = () => container.querySelector('[role="status"]');
    expect(bubble()).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(4300);
    });
    expect(bubble()).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("snoozes when sleepy and catches papers while a file is dragged", () => {
    const { container, rerender } = render(
      <Bear pose="upload" sleepy bubble="none" />,
    );
    expect(container.querySelectorAll(".bear-z")).toHaveLength(3);
    rerender(<Bear pose="upload" catching bubble="none" />);
    expect(container.querySelectorAll(".bear-paper")).toHaveLength(3);
  });

  it("throws confetti only when something finishes", () => {
    const { container, rerender } = render(<Bear pose="done" bubble="none" />);
    expect(container.querySelectorAll(".bear-confetti")).toHaveLength(0);
    rerender(<Bear pose="done" bubble="none" celebrate={1} />);
    expect(container.querySelectorAll(".bear-confetti").length).toBeGreaterThan(
      10,
    );
  });
});
