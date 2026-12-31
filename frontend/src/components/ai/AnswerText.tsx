import { ClaimMarker } from "./ClaimMarker";

export interface AnswerSentenceView {
  text: string;
  /** Null when a sentence rests on no claim. Such a sentence gets no marker. */
  marker: {
    number: number;
    claimId: string;
    claimText: string;
    status: string;
    humanConfirmed: boolean;
  } | null;
}

export interface AnswerTextProps {
  sentences: AnswerSentenceView[];
  activeClaimId: string | null;
  onSelectClaim: (claimId: string) => void;
}

/**
 * The answer as text. Model text is rendered as React text nodes, never as HTML, so markup
 * in an answer shows as written (frontend plan 6.7).
 */
export function AnswerText({ sentences, activeClaimId, onSelectClaim }: AnswerTextProps) {
  return (
    <p className="text-answer leading-[1.6] text-fg">
      {sentences.map((sentence, index) => {
        const marker = sentence.marker;
        return (
          <span key={index}>
            {sentence.text}
            {marker ? (
              <ClaimMarker
                number={marker.number}
                claimText={marker.claimText}
                status={marker.status}
                humanConfirmed={marker.humanConfirmed}
                active={activeClaimId === marker.claimId}
                onSelect={() => onSelectClaim(marker.claimId)}
              />
            ) : null}{" "}
          </span>
        );
      })}
    </p>
  );
}
