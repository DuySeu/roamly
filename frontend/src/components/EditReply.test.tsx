import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EditReply } from "./EditReply.tsx";

describe("EditReply", () => {
  it("only_the_changed_block_is_green", () => {
    render(<EditReply text={"Đã đổi:\n- Số người: 4 → 5\n\nMình đang tạm giữ giá cũ."} />);
    expect(screen.getByText("Đã đổi:").parentElement).toHaveClass("text-success");
    expect(screen.getByText("- Số người: 4 → 5").parentElement).toHaveClass("text-success");
    expect(screen.getByText("Mình đang tạm giữ giá cũ.")).not.toHaveClass("text-success");
  });

  it("a_reply_without_changes_stays_plain", () => {
    const { container } = render(<EditReply text="Chuyến đi đã đúng như vậy rồi, mình không đổi gì." />);
    expect(container.querySelector(".text-success")).toBeNull();
  });
});
