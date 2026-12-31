import type { EvidenceOut } from "../../../api/types";
import { PageImage } from "../PageImage";

/**
 * Which viewer shows a passage. Each kind gets its own renderer in phases 10.3 to 10.6;
 * until then every kind shows the passage body below.
 */
export type ViewerKind = "passage" | "page" | "table" | "code" | "record" | "transcript";

const KIND_BY_MODALITY: Record<string, ViewerKind> = {
  text: "passage",
  email: "passage",
  figure: "page",
  chart: "page",
  diagram: "page",
  image: "page",
  table: "table",
  spreadsheet_range: "table",
  code: "code",
  structured_record: "record",
  filing_fact: "record",
  health_record: "record",
  transcript: "transcript",
};

/** The viewer for a modality. An unknown modality shows as a passage: the text is the safe view. */
export function viewerKind(modality: string): ViewerKind {
  return KIND_BY_MODALITY[modality] ?? "passage";
}

/** The passage viewer: the stored text as plain text, then its page image if one exists. */
export function EvidenceViewer({ evidence }: { evidence: EvidenceOut }) {
  // Every kind uses this body until its renderer lands; viewerKind picks it in 10.3 to 10.6.
  return (
    <>
      <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg whitespace-pre-wrap">
        {evidence.content}
      </blockquote>
      <PageImage evidence={evidence} />
    </>
  );
}
