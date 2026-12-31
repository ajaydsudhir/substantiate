import { useState } from "react";
import type { BoundingBox, EvidenceOut } from "../../api/types";
import { useEvidenceImageUrl } from "../../api/queries";
import { Skeleton } from "../../components/ui/Skeleton";
import { boxPercent, ImageBox } from "./viewers/image";

function regionText(box: BoundingBox): string {
  return [box.x0, box.y0, box.x1, box.y1].map((value) => Math.round(value)).join(", ");
}

/**
 * The stored page image for a passage. The passage region is drawn over the image when the
 * API gives its pixel box; otherwise the region is stated as PDF-point coordinates.
 */
export function PageImage({
  evidence,
  sessionId = null,
}: {
  evidence: EvidenceOut;
  sessionId?: string | null;
}) {
  const { url, error } = useEvidenceImageUrl(
    evidence.image ? evidence.id : null,
    sessionId,
  );
  const [natural, setNatural] = useState<{ width: number; height: number } | null>(null);

  if (!evidence.image) {
    return (
      <p className="text-dense text-fg-muted">No page image is stored for this passage.</p>
    );
  }

  const page = evidence.location.page;
  const alt = `Page image of ${evidence.source.publisher ?? evidence.source.origin}${
    page !== null ? `, page ${page}` : ""
  }`;
  const boxPx = evidence.image.box_px;
  const percent = boxPx && natural ? boxPercent(boxPx, natural) : null;

  return (
    <figure className="flex flex-col gap-2">
      {error ? (
        <p role="alert" className="text-dense text-danger-text">
          The page image could not be loaded.
        </p>
      ) : url === null ? (
        <Skeleton className="h-48 w-full" />
      ) : (
        <div className="relative">
          <img
            src={url}
            alt={alt}
            onLoad={(event) =>
              setNatural({
                width: event.currentTarget.naturalWidth,
                height: event.currentTarget.naturalHeight,
              })
            }
            className="max-h-96 w-full rounded-control border border-border object-contain"
          />
          {percent ? <ImageBox percent={percent} /> : null}
        </div>
      )}
      {evidence.bbox ? (
        <figcaption className="text-dense text-fg-muted">
          Passage region (PDF points, x0, y0, x1, y1): {regionText(evidence.bbox)}.
          {boxPx
            ? ""
            : " A highlight box needs pixel coordinates, which the API does not return for this passage."}
        </figcaption>
      ) : null}
    </figure>
  );
}
