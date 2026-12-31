import type { EvidenceOut } from "../../../api/types";
import { PdfPassage } from "./pdf";
import { PageImage } from "../PageImage";
import { CodeViewer } from "./code";
import { FactView } from "./fact";
import { TableViewer } from "./table";
import { QuoteView, parseLegalQuote } from "./quote";
import { TranscriptView } from "./transcript";
import { TreeView } from "./tree";

/**
 * Which viewer shows a passage. A court opinion is recognised by its text, since the record
 * has no legal modality.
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
    case "transcript":
      return <TranscriptView content={content} />;
    default: {
      const quote = parseLegalQuote(content);
      if (quote !== null) return <QuoteView quote={quote} origin={source.origin} />;
      return (
        <blockquote className="border-l-2 border-border-strong pl-3 text-ui text-fg whitespace-pre-wrap">
          {content}
        </blockquote>
      );
    }
  }
}

/** The stored passage with its page image. Each kind has its own body. */
export function EvidenceViewer({
  evidence,
  sessionId = null,
}: {
  evidence: EvidenceOut;
  sessionId?: string | null;
}) {
  return (
    <>
      {body(evidence)}
      {evidence.source.document_url ? (
        <PdfPassage
          documentUrl={evidence.source.document_url}
          sessionId={sessionId}
          page={evidence.location.page}
          span={evidence.span}
        />
      ) : (
        <PageImage evidence={evidence} sessionId={sessionId} />
      )}
    </>
  );
}
