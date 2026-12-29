// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import * as contract from "../../src/api/contract";

/** The contract: docs/openapi.json at the repository root. */
const openapi = JSON.parse(
  readFileSync(new URL("../../../docs/openapi.json", import.meta.url), "utf8"),
) as { components: { schemas: Record<string, { properties?: Record<string, unknown> }> } };

function keysOf(name: string): string[] {
  const model = openapi.components.schemas[name];
  if (!model?.properties) throw new Error(`openapi model ${name} has no properties`);
  return Object.keys(model.properties).sort();
}

const schemaKeys = (shape: Record<string, unknown>) => Object.keys(shape).sort();

// Each Zod schema must list exactly the properties of its openapi model. Adding or renaming a
// field on either side fails here, so the UI cannot silently read a field the API no longer sends.
const PAIRS: [string, Record<string, unknown>][] = [
  ["SessionOut", contract.SessionSchema.shape],
  ["AskOut", contract.AskSchema.shape],
  ["DecisionOut", contract.DecisionSchema.shape],
  ["SourceOut", contract.SourceSchema.shape],
  ["CitedEvidenceOut", contract.CitedEvidenceSchema.shape],
  ["AnswerClaimOut", contract.AnswerClaimSchema.shape],
  ["AnswerSentenceOut", contract.AnswerSentenceSchema.shape],
  ["InvestigationDetailOut", contract.InvestigationDetailSchema.shape],
  ["BoundingBoxOut", contract.BoundingBoxSchema.shape],
  ["LocationOut", contract.EvidenceSchema.shape.location.shape],
  ["ImageOut", contract.EvidenceSchema.shape.image.unwrap().shape],
  ["EvidenceOut", contract.EvidenceSchema.shape],
  ["TraceEventOut", contract.TraceEventSchema.shape],
  ["CandidateOut", contract.CandidateSchema.shape],
  ["ReviewClaimOut", contract.ReviewClaimSchema.shape],
  ["ReviewOut", contract.ReviewSchema.shape],
];

describe("zod schemas match docs/openapi.json", () => {
  it.each(PAIRS)("%s has the same properties as its schema", (name, shape) => {
    expect(schemaKeys(shape)).toEqual(keysOf(name));
  });
});

describe("checked", () => {
  it("returns data that matches its schema", () => {
    const session = contract.checked(
      contract.SessionSchema,
      {
        id: "0b0c0d0e-0000-4000-8000-000000000001",
        status: "open",
        created_at: "2026-01-01T00:00:00Z",
        last_seen_at: "2026-01-01T00:00:00Z",
        closed_at: null,
      },
      "session",
    );
    expect(session.status).toBe("open");
  });

  it("throws a ContractError for a response that does not match", () => {
    expect(() =>
      contract.checked(contract.AskSchema, { investigation_id: "not-a-uuid" }, "ask"),
    ).toThrow(contract.ContractError);
  });
});
