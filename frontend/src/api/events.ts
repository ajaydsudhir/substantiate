import { ApiError, API_KEY_HEADER, failure, SESSION_HEADER } from "./client";
import { createSseParser, type SseEvent } from "../lib/sse";
import { useCredentials } from "../state/credentials";

/**
 * Opens the progress stream with fetch. EventSource cannot send the key headers, so it is not
 * used. Resolves when the server closes the stream; rejects on network or HTTP failure.
 */
export async function streamInvestigation({
  investigationId,
  sessionId,
  signal,
  onEvent,
}: {
  investigationId: string;
  sessionId: string;
  signal: AbortSignal;
  onEvent: (event: SseEvent) => void;
}): Promise<void> {
  const headers: Record<string, string> = {
    Accept: "text/event-stream",
    [SESSION_HEADER]: sessionId,
  };
  const key = useCredentials.getState().accessKey;
  if (key) headers[API_KEY_HEADER] = key;

  let response: Response;
  try {
    response = await fetch(`/v1/investigations/${investigationId}/events`, {
      headers,
      signal,
    });
  } catch (cause) {
    if (signal.aborted) throw cause;
    throw new ApiError(0, "The server could not be reached.");
  }
  if (!response.ok) {
    if (response.status === 401) useCredentials.getState().setAccessKey(null);
    throw failure(response, null);
  }
  if (!response.body) throw new ApiError(0, "The stream sent no body.");

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = createSseParser(onEvent);
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    parser.push(value);
  }
}
