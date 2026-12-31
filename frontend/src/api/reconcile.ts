import { apiFetch, ApiError } from "./client";
import { checked, SessionSchema } from "./contract";

/**
 * The ids the server no longer holds open: closed, expired, or unknown (404). Any other
 * failure keeps the id, so an outage or a refused key does not erase the tab's sessions.
 */
export async function closedSessionIds(ids: readonly string[]): Promise<string[]> {
  const results = await Promise.all(
    ids.map(async (id) => {
      try {
        const body = checked(
          SessionSchema,
          await apiFetch<unknown>(`/v1/sessions/${id}`),
          "session",
        );
        return body.status === "open" ? null : id;
      } catch (error) {
        return error instanceof ApiError && error.status === 404 ? id : null;
      }
    }),
  );
  return results.filter((id): id is string => id !== null);
}
