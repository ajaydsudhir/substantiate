/**
 * States of a future attachment. No route uses them yet: the v1.0 API has no upload route, so
 * the composer shows the control as unavailable (frontend plan 7.4). An upload needs its own ADR
 * before any UI beyond these types.
 */
export type AttachmentState =
  | { status: "unavailable"; reason: string }
  | { status: "idle" }
  | { status: "uploading"; name: string; progress: number }
  | { status: "ready"; name: string; attachmentId: string }
  | { status: "failed"; name: string; error: string };
