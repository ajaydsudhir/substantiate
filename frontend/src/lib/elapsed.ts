/** "42 s", or "1 min 5 s" from a start time. Used by the running status line. */
export function formatElapsed(startIso: string, nowMs: number): string {
  const started = Date.parse(startIso);
  if (Number.isNaN(started)) return "0 s";
  const seconds = Math.max(0, Math.floor((nowMs - started) / 1000));
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
