import { useState } from "react";
import { apiFetchBlob } from "../../api/client";
import { Button } from "../../components/ui/Button";

/**
 * The stored copy of the source's fetched page. It is fetched with the access headers and
 * saved as a file, never opened in a tab, so the page is not rendered on this origin.
 */
export function SnapshotLink({
  snapshotUrl,
  sessionId = null,
}: {
  snapshotUrl: string | null;
  sessionId?: string | null;
}) {
  const [failed, setFailed] = useState(false);
  if (snapshotUrl === null) return null;

  async function save() {
    if (snapshotUrl === null) return;
    setFailed(false);
    try {
      const blob = await apiFetchBlob(snapshotUrl, sessionId ?? undefined);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "snapshot";
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      setFailed(true);
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <Button variant="ghost" onClick={() => void save()}>
        Stored copy
      </Button>
      {failed ? (
        <span role="alert" className="text-dense text-danger-text">
          The stored copy could not be loaded.
        </span>
      ) : null}
    </span>
  );
}
