import { describe, expect, it } from "vitest";
import { buildAskBody, DEFAULT_OPTIONS } from "../../src/lib/ask-body";

describe("buildAskBody", () => {
  it("sends only the query when every option is at its default and no key is set", () => {
    expect(buildAskBody("q", DEFAULT_OPTIONS, {})).toEqual({ query: "q" });
  });

  it("sends exactly the options that differ from their defaults", () => {
    const body = buildAskBody(
      "q",
      { review: true, reviewBeforeAnswer: false, lowCost: true, source: "github" },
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
