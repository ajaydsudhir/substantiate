import { describe, expect, it } from "vitest";
import { createSseParser, type SseEvent } from "../../src/lib/sse";

function parse(chunks: string[]): SseEvent[] {
  const events: SseEvent[] = [];
  const parser = createSseParser((event) => events.push(event));
  chunks.forEach((chunk) => parser.push(chunk));
  return events;
}

describe("createSseParser", () => {
  it("reads event, id and data, and ignores comments", () => {
    const events = parse([': keep-alive\nevent: progress\nid: 3\ndata: {"steps":3}\n\n']);
    expect(events).toEqual([{ event: "progress", id: "3", data: '{"steps":3}' }]);
  });

  it("joins multi-line data with newlines", () => {
    expect(parse(["data: a\ndata: b\n\n"])[0]?.data).toBe("a\nb");
  });

  it("holds a line split across chunks until it is complete", () => {
    const events = parse(["event: pro", "gress\nid: 1\nda", 'ta: {"x":1}\n', "\n"]);
    expect(events).toEqual([{ event: "progress", id: "1", data: '{"x":1}' }]);
  });

  it("accepts CRLF line endings", () => {
    expect(parse(["event: done\r\ndata: {}\r\n\r\n"])).toEqual([
      { event: "done", id: null, data: "{}" },
    ]);
  });

  it("does not dispatch a blank line without data", () => {
    expect(parse(["\n\n: only a comment\n\n"])).toEqual([]);
  });

  it("resets the event name after each event", () => {
    const events = parse(["event: progress\ndata: 1\n\ndata: 2\n\n"]);
    expect(events.map((event) => event.event)).toEqual(["progress", "message"]);
  });
});
