import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { QuoteView, parseLegalQuote } from "../../src/features/panel/viewers/quote";
import {
  TranscriptView,
  formatTime,
  parseSegment,
} from "../../src/features/panel/viewers/transcript";

const OPINION =
  "US court opinion: Roe v. Wade, 410 U.S. 113 (scotus, filed 1973-01-22). " +
  "Excerpt: A right of privacy. " +
  "Source: CourtListener (Free Law Project), https://www.courtlistener.com/opinion/1/roe/.";

describe("parseSegment", () => {
  it("reads start, end and text from a timed segment", () => {
    expect(parseSegment("[12.30-15.20s] We agreed.")).toEqual({
      start: 12.3,
      end: 15.2,
      text: "We agreed.",
    });
  });

  it("gives null for text with no time", () => {
    expect(parseSegment("We agreed.")).toBeNull();
  });
});

describe("formatTime", () => {
  it("writes minutes, seconds and hundredths", () => {
    expect(formatTime(12.3)).toBe("0:12.30");
    expect(formatTime(75.5)).toBe("1:15.50");
  });
});

describe("TranscriptView", () => {
  it("shows the time range and the words of the segment", () => {
    render(<TranscriptView content="[12.30-15.20s] We agreed." />);

    expect(screen.getByText("0:12.30 to 0:15.20")).toBeInTheDocument();
    expect(screen.getByText("We agreed.")).toBeInTheDocument();
  });

  it("says that playback is not available yet, and offers no player", () => {
    render(<TranscriptView content="[12.30-15.20s] We agreed." />);

    expect(screen.getByText(/Playback needs the stored media/)).toBeInTheDocument();
    expect(document.querySelector("audio, video")).toBeNull();
  });

  it("shows text that is not a timed segment as written", () => {
    render(<TranscriptView content="No timing here" />);

    expect(screen.getByText("No timing here")).toBeInTheDocument();
  });
});

describe("parseLegalQuote", () => {
  it("reads case, citation, court, filing date and excerpt", () => {
    expect(parseLegalQuote(OPINION)).toEqual({
      caseName: "Roe v. Wade",
      citation: "410 U.S. 113",
      court: "scotus",
      filed: "1973-01-22",
      excerpt: "A right of privacy",
    });
  });

  it("allows an opinion with no excerpt", () => {
    const bare =
      "US court opinion: X v. Y, no reporter citation given (ca1, filed 2020-02-03). " +
      "Source: CourtListener (Free Law Project), https://www.courtlistener.com/opinion/2/x/.";
    expect(parseLegalQuote(bare)?.excerpt).toBeUndefined();
  });

  it("gives null for text that is not a court opinion", () => {
    expect(parseLegalQuote("A plain passage.")).toBeNull();
  });
});

describe("QuoteView", () => {
  it("shows the court, the date, the case and the excerpt", () => {
    const quote = parseLegalQuote(OPINION);
    if (quote === null) throw new Error("fixture must parse");
    render(
      <QuoteView quote={quote} origin="https://www.courtlistener.com/opinion/1/roe/" />,
    );

    expect(screen.getByText("scotus")).toBeInTheDocument();
    expect(screen.getByText("1973-01-22")).toBeInTheDocument();
    expect(screen.getByText("Roe v. Wade")).toBeInTheDocument();
    expect(screen.getByText("A right of privacy")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Court opinion" })).toHaveAttribute(
      "href",
      "https://www.courtlistener.com/opinion/1/roe/",
    );
  });
});
