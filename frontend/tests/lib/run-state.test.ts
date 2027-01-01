import { describe, expect, it } from "vitest";
import type { InvestigationDetail } from "../../src/api/types";
import { isActive, runStateOf } from "../../src/lib/run-state";

function detail(status: string): InvestigationDetail {
  return {
    id: "i1",
    session_id: "s1",
    query: "q",
    status,
    stage: null,
    answer: null,
    answer_status: null,
    answer_confidence: null,
    sentences: [],
    claims: [],
    gaps: [],
    steps: 0,
    spent_usd: null,
    cost_cap_usd: null,
    failure: null,
    created_at: "2026-01-01T00:00:00Z",
    options: {},
    finished_at: null,
    supported_claims: 0,
    total_claims: 0,
    activity: [],
  };
}

describe("runStateOf", () => {
  it("maps each API status to a run state", () => {
    expect(runStateOf(detail("running"))).toBe("running");
    expect(runStateOf(detail("awaiting_review"))).toBe("paused");
    expect(runStateOf(detail("answered"))).toBe("answered");
    expect(runStateOf(detail("failed"))).toBe("failed");
  });

  it("shows submitting before any snapshot, and idle otherwise", () => {
    expect(runStateOf(undefined, true)).toBe("submitting");
    expect(runStateOf(undefined)).toBe("idle");
  });

  it("treats an unknown status as running, so polling continues", () => {
    expect(runStateOf(detail("something_new"))).toBe("running");
  });

  it("counts running, paused and submitting as active", () => {
    expect(isActive("running")).toBe(true);
    expect(isActive("paused")).toBe(true);
    expect(isActive("submitting")).toBe(true);
    expect(isActive("answered")).toBe(false);
    expect(isActive("failed")).toBe(false);
  });
});
