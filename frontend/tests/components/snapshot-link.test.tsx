import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetchBlob } from "../../src/api/client";
import { SnapshotLink } from "../../src/features/panel/SnapshotLink";

vi.mock("../../src/api/client", () => ({
  apiFetchBlob: vi.fn(),
}));

const created: string[] = [];

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => {
    created.push("blob:test");
    return "blob:test";
  });
  URL.revokeObjectURL = vi.fn();
  vi.mocked(apiFetchBlob).mockResolvedValue(
    new Blob(["<p>page</p>"], { type: "text/plain" }),
  );
});

afterEach(() => {
  vi.clearAllMocks();
  created.length = 0;
});

describe("SnapshotLink", () => {
  it("shows nothing when the source keeps no snapshot", () => {
    render(<SnapshotLink snapshotUrl={null} />);

    expect(screen.queryByRole("button", { name: "Stored copy" })).toBeNull();
  });

  it("fetches the snapshot with the access headers and saves it, not opening it", async () => {
    const user = userEvent.setup();
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    render(<SnapshotLink snapshotUrl="/v1/evidence/e1/snapshot" />);

    await user.click(screen.getByRole("button", { name: "Stored copy" }));

    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(apiFetchBlob).toHaveBeenCalledWith("/v1/evidence/e1/snapshot", undefined);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:test");
    click.mockRestore();
  });

  it("says when the copy could not be loaded", async () => {
    const user = userEvent.setup();
    vi.mocked(apiFetchBlob).mockRejectedValue(new Error("gone"));
    render(<SnapshotLink snapshotUrl="/v1/evidence/e1/snapshot" />);

    await user.click(screen.getByRole("button", { name: "Stored copy" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The stored copy could not be loaded.",
    );
  });
});
