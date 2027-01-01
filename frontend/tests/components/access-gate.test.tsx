import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AccessGate } from "../../src/features/access/AccessGate";
import { useCredentials } from "../../src/state/credentials";

const KEY = "k".repeat(40);

/** The server's key status: every base key set, or only the given ones. */
function serverStatus(configured: string[]) {
  const base = [
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "TAVILY_API_KEY",
  ].map((variable) => ({ variable, configured: configured.includes(variable) }));
  return {
    base,
    base_ready: base.every((row) => row.configured),
    add_ons: [],
  };
}

function respondWith(status: number, body: unknown) {
  const fetchMock = vi.fn(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("AccessGate", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
    useCredentials.setState({ accessKey: null, providerKeys: {} });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("refuses an empty key and stores nothing", async () => {
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter the access key");
    expect(useCredentials.getState().accessKey).toBeNull();
  });

  it("opens the workspace without asking for provider keys when the server holds all base keys", async () => {
    const fetchMock = respondWith(200, serverStatus(serverStatusAll()));
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), KEY);
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => expect(useCredentials.getState().accessKey).toBe(KEY));
    expect(useCredentials.getState().providerKeys).toEqual({});
    expect(screen.queryByLabelText("Tavily API key")).toBeNull();
    // The key is checked in the header of the status call, not in the URL.
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/v1/sources/status");
    expect((init.headers as Record<string, string>)["X-API-Key"]).toBe(KEY);
  });

  it("asks only for the base keys the server lacks", async () => {
    respondWith(
      200,
      serverStatus(["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"]),
    );
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), KEY);
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByLabelText("Tavily API key")).toBeInTheDocument();
    expect(screen.queryByLabelText("OpenAI API key")).toBeNull();
    expect(useCredentials.getState().accessKey).toBeNull();

    await user.type(screen.getByLabelText("Tavily API key"), "tvly-test");
    await user.click(screen.getByRole("button", { name: "Open workspace" }));
    expect(useCredentials.getState().providerKeys).toEqual({ tavily_api_key: "tvly-test" });
    expect(useCredentials.getState().accessKey).toBe(KEY);
  });

  it("refuses a key the server rejects and stores nothing", async () => {
    respondWith(401, { detail: "Invalid API key" });
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), KEY);
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("refused this access key");
    expect(useCredentials.getState().accessKey).toBeNull();
    expect(sessionStorage.getItem("substantiate.credentials") ?? "").not.toContain(KEY);
  });

  it("keeps the key in sessionStorage only, never in localStorage or the URL", async () => {
    respondWith(200, serverStatus(serverStatusAll()));
    const user = userEvent.setup();
    render(<AccessGate />);
    await user.type(screen.getByLabelText("Access key"), KEY);
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => expect(useCredentials.getState().accessKey).toBe(KEY));
    expect(sessionStorage.getItem("substantiate.credentials")).toContain(KEY);
    expect(localStorage.length).toBe(0);
    expect(window.location.search).toBe("");
  });
});

function serverStatusAll(): string[] {
  return ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY"];
}
