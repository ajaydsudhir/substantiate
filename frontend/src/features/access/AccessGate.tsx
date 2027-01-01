import { useState, type FormEvent } from "react";
import { ApiError, apiFetch } from "../../api/client";
import { checked, SourceStatusSchema } from "../../api/contract";
import type { ProviderKeysIn } from "../../api/types";
import { KEYS_NOTE } from "../../copy/strings";
import { Button } from "../../components/ui/Button";
import { Input } from "../../components/ui/Input";
import { useCredentials } from "../../state/credentials";
import { PROVIDER_FIELDS, type ProviderField } from "../../lib/provider-keys";

/**
 * Shown when no access key is set. The key is checked against the server before it is
 * stored (frontend plan 6.5). If the server already holds every base key, the gate opens
 * the workspace at once. Otherwise it asks only for the base keys the server lacks.
 */
export function AccessGate() {
  const setAccessKey = useCredentials((state) => state.setAccessKey);
  const setProviderKeys = useCredentials((state) => state.setProviderKeys);
  const [accessKey, setKey] = useState("");
  const [keys, setKeys] = useState<ProviderKeysIn>({});
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  // Base-key fields still to fill after the key is checked. Null while the key is asked for.
  const [missing, setMissing] = useState<ProviderField[] | null>(null);

  async function checkKey(trimmed: string) {
    setChecking(true);
    try {
      const status = checked(
        SourceStatusSchema,
        await apiFetch<unknown>("/v1/sources/status", { accessKey: trimmed }),
        "sources-status",
      );
      if (status.base_ready) {
        commit(trimmed, {});
        return;
      }
      const unset = new Set(
        status.base.filter((row) => !row.configured).map((row) => row.variable),
      );
      // The field key is the variable in lower case: openai_api_key -> OPENAI_API_KEY.
      setMissing(PROVIDER_FIELDS.filter((field) => unset.has(field.key.toUpperCase())));
      setError(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 401
          ? "The server refused this access key."
          : caught instanceof Error
            ? caught.message
            : "The key could not be checked.",
      );
    } finally {
      setChecking(false);
    }
  }

  function commit(trimmed: string, provided: ProviderKeysIn) {
    setProviderKeys(provided);
    setAccessKey(trimmed);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = accessKey.trim();
    if (trimmed === "") {
      setError("Enter the access key for this server.");
      return;
    }
    if (missing === null) {
      void checkKey(trimmed);
      return;
    }
    commit(trimmed, keys);
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 p-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-page font-medium">Substantiate</h1>
        <p className="text-ui text-fg-muted">
          Enter the access key for this server to ask questions.
        </p>
      </div>
      <form onSubmit={submit} className="flex flex-col gap-4" aria-label="Access">
        <label htmlFor="access-key" className="flex flex-col gap-1 text-ui font-medium">
          Access key
          <Input
            id="access-key"
            type="password"
            name="access-key"
            autoComplete="off"
            spellCheck={false}
            aria-required="true"
            value={accessKey}
            onChange={(event) => setKey(event.target.value)}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? "access-error" : undefined}
            readOnly={missing !== null}
          />
        </label>
        {error ? (
          <p id="access-error" role="alert" className="text-dense text-danger-text">
            {error}
          </p>
        ) : null}

        {missing !== null && missing.length > 0 ? (
          <fieldset className="flex flex-col gap-3 rounded-panel border border-border p-4">
            <legend className="px-1 text-ui font-medium">Base keys the server lacks</legend>
            <p className="text-dense text-fg-muted">
              Every question needs these keys. A run that still lacks one stops before any
              call and names the key. {KEYS_NOTE}.
            </p>
            {missing.map((field) => (
              <label
                key={field.key}
                htmlFor={`provider-${field.key}`}
                className="flex flex-col gap-1 text-dense"
              >
                {field.label}
                <Input
                  id={`provider-${field.key}`}
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={keys[field.key] ?? ""}
                  onChange={(event) =>
                    setKeys({ ...keys, [field.key]: event.target.value })
                  }
                />
              </label>
            ))}
          </fieldset>
        ) : null}

        <Button variant="primary" type="submit" className="self-start" disabled={checking}>
          {missing === null ? "Continue" : "Open workspace"}
        </Button>
      </form>
    </main>
  );
}
