export interface SseEvent {
  event: string;
  data: string;
  id: string | null;
}

/**
 * Incremental parser for text/event-stream. Chunks may split lines anywhere; a complete
 * event is passed on at each blank line. Comments (lines starting with ":") are ignored.
 */
export function createSseParser(onEvent: (event: SseEvent) => void) {
  let pending = "";
  let event = "message";
  let data: string[] = [];
  let id: string | null = null;

  function dispatch() {
    if (data.length > 0) onEvent({ event, data: data.join("\n"), id });
    event = "message";
    data = [];
    id = null;
  }

  function handle(line: string) {
    if (line === "") return dispatch();
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
    else if (field === "id") id = value;
  }

  return {
    push(chunk: string) {
      pending += chunk;
      const lines = pending.split(/\r?\n/);
      pending = lines.pop() ?? "";
      lines.forEach(handle);
    },
  };
}
