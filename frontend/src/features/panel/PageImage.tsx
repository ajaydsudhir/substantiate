import type { BoundingBox, EvidenceOut } from "../../api/types";
import { useEvidenceImageUrl } from "../../api/queries";
import { Skeleton } from "../../components/ui/Skeleton";

function regionText(box: BoundingBox): string {
  return [box.x0, box.y0, box.x1, box.y1].map((value) => Math.round(value)).join(", ");
}

/**
 * The stored page image for a passage. The API gives the region in PDF points only, not in
 * image pixels, so the region is stated as coordinates rather than drawn (frontend plan 8.5).
 */
export function PageImage({ evidence }: { evidence: EvidenceOut }) {
  const { url, error } = useEvidenceImageUrl(evidence.image ? evidence.id : null);

  if (!evidence.image) {
    return (
      <p className="text-dense text-fg-muted">No page image is stored for this passage.</p>
    );
  }

  const page = evidence.location.page;
  const alt = `Page image of ${evidence.source.publisher ?? evidence.source.origin}${
    page !== null ? `, page ${page}` : ""
  }`;

  return (
    <figure className="flex flex-col gap-2">
      {error ? (
        <p role="alert" className="text-dense text-danger-text">
          The page image could not be loaded.
        </p>
      ) : url === null ? (
        <Skeleton className="h-48 w-full" />
      ) : (
        <img
          src={url}
          alt={alt}
          className="max-h-96 w-full rounded-control border border-border object-contain"
        />
      )}
      {evidence.bbox ? (
        <figcaption className="text-dense text-fg-muted">
          Passage region (PDF points, x0, y0, x1, y1): {regionText(evidence.bbox)}. A
          highlight box needs pixel coordinates, which the API does not return yet.
        </figcaption>
      ) : null}
    </figure>
  );
}
