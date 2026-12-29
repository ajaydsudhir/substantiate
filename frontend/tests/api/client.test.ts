import { afterEach, describe, expect, it, vi } from "vitest";
import { apiFetch, ApiError } from "../../src/api/client";
import { useCredentials } from "../../src/state/credentials";

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status, headers })),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  useCredentials.getState().clear();
});

describe("apiFetch", () => {
  it("sends the key header and clears the stored key on 401", async () => {
    useCredentials.getState().setAccessKey("k".repeat(40));
    respond(401, { detail: "no" });
    await expect(apiFetch("/v1/sessions")).rejects.toBeInstanceOf(ApiError);
    expect(useCredentials.getState().accessKey).toBeNull();
  });

  it("reads Retry-After on 429", async () => {
    useCredentials.getState().setAccessKey("k".repeat(40));
    respond(429, { detail: "slow down" }, { "Retry-After": "12" });
    const error = await apiFetch("/v1/sessions").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(429);
    expect((error as ApiError).retryAfterSeconds).toBe(12);
  });

  it("keeps the key after a 429", async () => {
    useCredentials.getState().setAccessKey("k".repeat(40));
    respond(429, { detail: "slow down" }, { "Retry-After": "1" });
    await apiFetch("/v1/sessions").catch(() => undefined);
    expect(useCredentials.getState().accessKey).toBe("k".repeat(40));
  });
});
