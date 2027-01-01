import { describe, expect, it } from "vitest";
import { buildAskBody, DEFAULT_OPTIONS } from "../../src/lib/ask-body";

describe("buildAskBody", () => {
  it("sends only the query when every option is at its default and no key is set", () => {
    expect(buildAskBody("q", DEFAULT_OPTIONS, {})).toEqual({ query: "q" });
  });

  it("sends exactly the options that differ from their defaults", () => {
    const body = buildAskBody(
      "q",
      {
        review: true,
        reviewBeforeAnswer: false,
        lowCost: true,
        mode: "normal",
        source: "github",
      },
      {},
    );
    expect(body).toEqual({ query: "q", review: true, low_cost: true, source: "github" });
  });

  it("sends only the provider keys that are set", () => {
    const body = buildAskBody("q", DEFAULT_OPTIONS, {
      anthropic_api_key: "sk-test",
      openai_api_key: "   ",
    });
    expect(body.keys).toEqual({ anthropic_api_key: "sk-test" });
  });
});

describe("buildAskBody speed mode", () => {
  it("sends mode fast only when fast is chosen", () => {
    expect(buildAskBody("q", { ...DEFAULT_OPTIONS, mode: "fast" }, {})).toEqual({
      query: "q",
      mode: "fast",
    });
    expect(buildAskBody("q", DEFAULT_OPTIONS, {})).not.toHaveProperty("mode");
  });

  it("drops the review options in fast mode, since fast takes no review pause", () => {
    const body = buildAskBody(
      "q",
      {
        ...DEFAULT_OPTIONS,
        mode: "fast",
        review: true,
        reviewBeforeAnswer: true,
      },
      {},
    );
    expect(body).toEqual({ query: "q", mode: "fast" });
  });
});

describe("buildAskBody numbers", () => {
  it("never turns a value into a float: the body holds only strings, booleans and the query", () => {
    const body = buildAskBody(
      "q",
      {
        review: true,
        reviewBeforeAnswer: true,
        lowCost: true,
        mode: "normal",
        source: "github",
      },
      { anthropic_api_key: "sk-test" },
    );
    const json = JSON.parse(JSON.stringify(body)) as Record<string, unknown>;
    expect(JSON.stringify(json)).not.toMatch(/:\s*-?\d/);
    expect(json).toEqual({
      query: "q",
      review: true,
      review_before_answer: true,
      low_cost: true,
      source: "github",
      keys: { anthropic_api_key: "sk-test" },
    });
  });
});
