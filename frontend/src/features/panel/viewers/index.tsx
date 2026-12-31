import type { EvidenceOut } from "../../../api/types";
import { PageImage } from "../PageImage";
import { CodeViewer } from "./code";
import { FactView } from "./fact";
import { TableViewer } from "./table";
import { TreeView } from "./tree";

/**
 * Which viewer shows a passage. Transcript and legal-quote renderers come in 10.6; until then
 * transcripts show the passage text.
 */
export type ViewerKind =
  "passage" | "page" | "table" | "code" | "tree" | "fact" | "transcript";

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
  structured_record: "tree",
  filing_fact: "fact",
  health_record: "tree",
  transcript: "transcript",
};

/** The viewer for a modality. An unknown modality shows as a passage: the text is the safe view. */
export function viewerKind(modality: string): ViewerKind {
  return KIND_BY_MODALITY[modality] ?? "passage";
}

function body(evidence: EvidenceOut) {
  const { content, location, source } = evidence;
  switch (viewerKind(evidence.modality)) {
    case "table":
      return <TableViewer content={content} />;
    case "code":
      return <CodeViewer content={content} section={location.section} />;
    case "tree":
      return <TreeView content={content} />;
    case "fact":
      return <FactView content={content} origin={source.origin} />;
    default:
      return (
        <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg whitespace-pre-wrap">
          {content}
        </blockquote>
      );
  }
}

/** The stored passage with its page image. Each kind has its own body. */
export function EvidenceViewer({ evidence }: { evidence: EvidenceOut }) {
  return (
    <>
      {body(evidence)}
      <PageImage evidence={evidence} />
    </>
  );
}
