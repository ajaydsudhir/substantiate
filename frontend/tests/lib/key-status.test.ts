import { describe, expect, it } from "vitest";
import { baseKeyState } from "../../src/lib/key-status";

describe("baseKeyState", () => {
  it("counts a key typed in this tab, even when the server has none", () => {
    expect(baseKeyState("OPENAI_API_KEY", false, { openai_api_key: "sk-x" })).toBe("tab");
  });

  it("counts a key configured on the server when the tab has none", () => {
    expect(baseKeyState("TAVILY_API_KEY", true, {})).toBe("server");
  });

  it("reports missing when neither the tab nor the server has the key", () => {
    expect(baseKeyState("GEMINI_API_KEY", false, {})).toBe("missing");
  });

  it("treats an empty tab key as not set", () => {
    expect(baseKeyState("ANTHROPIC_API_KEY", false, { anthropic_api_key: "" })).toBe(
      "missing",
    );
  });
});
