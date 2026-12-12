import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Bear } from "@/components/bear/Bear";

describe("Bear", () => {
  it("is decoration only: no button to poke, hidden from screen readers", () => {
    const { container } = render(<Bear pose="read" />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
  });

  it("crossfades to a new pose instead of swapping the picture", () => {
    const { container, rerender } = render(<Bear pose="read" />);
    expect(container.querySelectorAll("img")).toHaveLength(1);
    rerender(<Bear pose="scan" />);
    expect(container.querySelectorAll("img")).toHaveLength(2);
    expect(container.querySelector(".animate-pose-out")).toBeInTheDocument();
  });

  it("snoozes when sleepy and catches papers while a file is dragged", () => {
    const { container, rerender } = render(<Bear pose="upload" sleepy />);
    expect(container.querySelectorAll(".bear-z")).toHaveLength(3);
    rerender(<Bear pose="upload" catching />);
    expect(container.querySelectorAll(".bear-paper")).toHaveLength(3);
  });

  it("throws confetti only when something finishes", () => {
    const { container, rerender } = render(<Bear pose="done" />);
    expect(container.querySelectorAll(".bear-confetti")).toHaveLength(0);
    rerender(<Bear pose="done" celebrate={1} />);
    expect(container.querySelectorAll(".bear-confetti").length).toBeGreaterThan(
      10,
    );
  });
});
