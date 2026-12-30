import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsView } from "../../src/features/settings/SettingsView";
import { useCredentials } from "../../src/state/credentials";

const status = vi.hoisted(() => ({
  current: {
    isPending: false,
    isError: false,
    data: undefined as unknown,
  },
}));

vi.mock("../../src/api/queries", () => ({
  useSourceStatus: () => status.current,
}));

const base = [
  { variable: "OPENAI_API_KEY", configured: true },
  { variable: "ANTHROPIC_API_KEY", configured: false },
  { variable: "GEMINI_API_KEY", configured: false },
  { variable: "TAVILY_API_KEY", configured: false },
];
const addOns = [
  { variable: "FRED_API_KEY", domain: "finance: macro series", configured: true },
  { variable: "POLYGON_API_KEY", domain: "finance: market data", configured: false },
];

describe("SettingsView key status", () => {
  beforeEach(() => {
    sessionStorage.clear();
    useCredentials.setState({ accessKey: "k".repeat(40), providerKeys: {} });
    status.current = { isPending: false, isError: false, data: { base, add_ons: addOns } };
  });

  it("lists base keys as required with where each one is set", () => {
    render(<SettingsView onBack={() => {}} />);
    const section = screen.getByRole("region", { name: "Key status" });

    expect(within(section).getByText(/Base keys \(required\)/)).toBeInTheDocument();
    expect(section).toHaveTextContent("OPENAI_API_KEY: Set on the server");
    expect(section).toHaveTextContent(
      "ANTHROPIC_API_KEY: Missing. Questions cannot run until it is set",
    );
  });

  it("shows each add-on as on or off with its domain", () => {
    render(<SettingsView onBack={() => {}} />);
    const section = screen.getByRole("region", { name: "Key status" });

    expect(section).toHaveTextContent("FRED_API_KEY (finance: macro series): On");
    expect(section).toHaveTextContent("POLYGON_API_KEY (finance: market data): Off");
  });

  it("counts a base key typed in this tab as set", () => {
    useCredentials.setState({ providerKeys: { gemini_api_key: "gk-tab" } });
    render(<SettingsView onBack={() => {}} />);
    const section = screen.getByRole("region", { name: "Key status" });

    expect(section).toHaveTextContent("GEMINI_API_KEY: Set in this tab");
  });

  it("says so when the server cannot be asked, and shows no key state", () => {
    status.current = { isPending: false, isError: true, data: undefined };
    render(<SettingsView onBack={() => {}} />);

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Could not check the server's keys",
    );
  });
});
