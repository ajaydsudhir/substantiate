import { cleanup } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";

// Globals are off, so Testing Library cannot register its own cleanup. Unmount after each test.
afterEach(() => {
  cleanup();
});

// jsdom has no layout engine. Radix Popper and the resizable panels observe element sizes.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
