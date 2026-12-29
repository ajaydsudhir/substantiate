import { useState } from "react";
import { Button } from "../ui/Button";

/** Copies a plain-text citation. The result is announced in a status region. */
export function CopyCitation({ text }: { text: string }) {
  const [result, setResult] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setResult("copied");
    } catch {
      setResult("failed");
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <Button onClick={() => void copy()}>Copy citation</Button>
      <span role="status" className="text-dense text-fg-muted">
        {result === "copied" ? "Copied" : result === "failed" ? "Copy failed" : ""}
      </span>
    </span>
  );
}
