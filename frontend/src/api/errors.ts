import { ApiError } from "./client";
import { ContractError } from "./contract";

/** The message the user sees for a failed call (frontend plan 6.5). */
export function errorMessage(error: unknown): string {
  if (error instanceof ContractError) return error.message;
  if (!(error instanceof ApiError)) {
    return "Something went wrong. Try again.";
  }
  switch (error.status) {
    case 401:
      return "The access key was refused. Enter it again.";
    case 403:
      return "Not allowed for this key.";
    case 404:
      // The server's 404 text says what is missing (for example, a question that is not
      // in the replay set). A generic text is the fallback.
      return error.message || "This item no longer exists.";
    case 409:
      return "A run is already waiting for a decision.";
    case 422:
      return error.message;
    case 429:
      return error.retryAfterSeconds
        ? `Too many requests. Try again in ${error.retryAfterSeconds} s.`
        : "Too many requests. Try again shortly.";
    case 0:
      return "The server could not be reached. Check the connection and try again.";
    default:
      return error.status >= 500 ? "The server failed. Try again." : error.message;
  }
}
