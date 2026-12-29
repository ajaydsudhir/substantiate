import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { UnavailableControl } from "../../src/components/ui/UnavailableControl";
import { UNAVAILABLE_REASON } from "../../src/copy/strings";

describe("UnavailableControl", () => {
  it("stays focusable and states its reason to assistive technology", () => {
    render(
      <UnavailableControl
        icon={null}
        label="Attach"
        reason={UNAVAILABLE_REASON.attachment}
      />,
    );
    const button = screen.getByRole("button", { name: "Attach" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();
    const describedBy = button.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy as string)?.textContent).toBe(
      UNAVAILABLE_REASON.attachment,
    );
  });
});
