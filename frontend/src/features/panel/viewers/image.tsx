import type { BoundingBox } from "../../../api/types";

export interface Percent {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * A pixel box as percentages of the displayed image, clamped to its edges. Null when the
 * image size is not known yet (before the image has loaded).
 */
export function boxPercent(
  box: BoundingBox,
  natural: { width: number; height: number },
): Percent | null {
  if (natural.width <= 0 || natural.height <= 0) return null;
  const x0 = clamp(box.x0 / natural.width);
  const y0 = clamp(box.y0 / natural.height);
  const x1 = clamp(box.x1 / natural.width);
  const y1 = clamp(box.y1 / natural.height);
  return {
    left: round(x0 * 100),
    top: round(y0 * 100),
    width: round((x1 - x0) * 100),
    height: round((y1 - y0) * 100),
  };
}

function clamp(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function round(value: number): number {
  return Math.round(value * 100) / 100;
}

/** The outline of a passage region, drawn over the page image. */
export function ImageBox({ percent }: { percent: Percent }) {
  return (
    <div
      aria-hidden="true"
      data-testid="image-box"
      className="pointer-events-none absolute border-2 border-accent"
      style={{
        left: `${percent.left}%`,
        top: `${percent.top}%`,
        width: `${percent.width}%`,
        height: `${percent.height}%`,
      }}
    />
  );
}
