import { describe, expect, it } from "vitest";
import { ApiError } from "../../src/api/client";
import { errorMessage } from "../../src/api/errors";

describe("errorMessage", () => {
  it.each([
    [401, "The access key was refused. Enter it again."],
    [403, "Not allowed for this key."],
    [409, "A run is already waiting for a decision."],
    [500, "The server failed. Try again."],
    [0, "The server could not be reached. Check the connection and try again."],
  ])("maps status %i", (status, expected) => {
    expect(errorMessage(new ApiError(status, "server text"))).toBe(expected);
  });

  it("shows the server text for 404, so the user learns what is missing", () => {
    expect(errorMessage(new ApiError(404, "investigation not found"))).toBe(
      "investigation not found",
    );
  });

  it("falls back to a generic 404 text when the server sends none", () => {
    expect(errorMessage(new ApiError(404, ""))).toBe("This item no longer exists.");
  });

  it("shows the retry time for 429", () => {
    expect(errorMessage(new ApiError(429, "slow down", 12))).toBe(
      "Too many requests. Try again in 12 s.",
    );
  });

  it("shows the server's field message for 422", () => {
    expect(errorMessage(new ApiError(422, "query is too long"))).toBe("query is too long");
  });

  it("falls back to a generic message for anything else", () => {
    expect(errorMessage(new Error("boom"))).toBe("Something went wrong. Try again.");
  });
});
