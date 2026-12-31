import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../src/api/client";
import { closedSessionIds } from "../../src/api/reconcile";
import { useWorkspace } from "../../src/state/workspace";

vi.mock("../../src/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../src/api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const OPEN = "11111111-1111-4111-8111-111111111111";
const CLOSED = "22222222-2222-4222-8222-222222222222";
const GONE = "33333333-3333-4333-8333-333333333333";
const OFFLINE = "44444444-4444-4444-8444-444444444444";

const session = (id: string, status: "open" | "closed") => ({
  id,
  status,
  created_at: "2026-12-31T10:00:00Z",
  last_seen_at: "2026-12-31T10:00:00Z",
  closed_at: status === "closed" ? "2026-12-31T11:00:00Z" : null,
});

beforeEach(() => {
  vi.mocked(apiFetch).mockReset();
});

describe("closedSessionIds", () => {
  it("returns closed and unknown sessions, keeps open ones and outages", async () => {
    vi.mocked(apiFetch).mockImplementation(async (path: string) => {
      if (path.endsWith(OPEN)) return session(OPEN, "open");
      if (path.endsWith(CLOSED)) return session(CLOSED, "closed");
      if (path.endsWith(GONE)) throw new ApiError(404, "session not found");
      throw new ApiError(0, "The server could not be reached.");
    });

    const closed = await closedSessionIds([OPEN, CLOSED, GONE, OFFLINE]);

    expect(closed).toEqual([CLOSED, GONE]);
  });

  it("the store drops only the ids it is told to drop", () => {
    useWorkspace.setState({
      sessions: [
        { id: "a", title: "A", createdAt: "x", investigationIds: [] },
        { id: "b", title: "B", createdAt: "x", investigationIds: [] },
      ],
    });

    useWorkspace.getState().dropSessions(["a"]);

    expect(useWorkspace.getState().sessions.map((item) => item.id)).toEqual(["b"]);
  });
});
