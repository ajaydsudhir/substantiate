import type { EvidenceOut } from "../../../api/types";
import { PageImage } from "../PageImage";
import { TableViewer } from "./table";

/**
 * Which viewer shows a passage. Renderers for code, records and transcripts come in 10.5
 * and 10.6; until then those kinds show the passage text.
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

/** The stored passage with its page image. Table passages are shown as a grid. */
export function EvidenceViewer({ evidence }: { evidence: EvidenceOut }) {
  return (
    <>
      {viewerKind(evidence.modality) === "table" ? (
        <TableViewer content={evidence.content} />
      ) : (
        <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg whitespace-pre-wrap">
          {evidence.content}
        </blockquote>
      )}
      <PageImage evidence={evidence} />
    </>
  );
}
