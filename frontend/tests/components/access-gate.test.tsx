import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { AccessGate } from "../../src/features/access/AccessGate";
import { useCredentials } from "../../src/state/credentials";

describe("AccessGate", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    useCredentials.setState({ accessKey: null, providerKeys: {} });
  });

  it("refuses an empty key and stores nothing", async () => {
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter the access key");
    expect(useCredentials.getState().accessKey).toBeNull();
  });

  it("keeps the key in sessionStorage only, never in localStorage or the URL", async () => {
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), "k".repeat(40));
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(useCredentials.getState().accessKey).toBe("k".repeat(40));
    expect(sessionStorage.getItem("substantiate.credentials")).toContain("k".repeat(40));
    expect(localStorage.length).toBe(0);
    expect(window.location.search).toBe("");
  });

  it("holds provider keys in the same tab-scoped store", async () => {
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), "k".repeat(40));
    await user.type(screen.getByLabelText("Tavily API key"), "tvly-test");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(useCredentials.getState().providerKeys).toEqual({ tavily_api_key: "tvly-test" });
  });
});
