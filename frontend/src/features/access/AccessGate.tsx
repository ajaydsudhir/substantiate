import { useState, type FormEvent } from "react";
import type { ProviderKeysIn } from "../../api/types";
import { KEYS_NOTE } from "../../copy/strings";
import { Button } from "../../components/ui/Button";
import { Input } from "../../components/ui/Input";
import { useCredentials } from "../../state/credentials";

const PROVIDER_FIELDS: Array<{ key: keyof ProviderKeysIn; label: string }> = [
  { key: "anthropic_api_key", label: "Anthropic API key" },
  { key: "openai_api_key", label: "OpenAI API key" },
  { key: "gemini_api_key", label: "Gemini API key" },
  { key: "tavily_api_key", label: "Tavily API key" },
];

/**
 * Shown when no access key is set. The key is checked on the first request: a refused key
 * returns here, and it is not kept (frontend plan 6.5).
 */
export function AccessGate() {
  const setAccessKey = useCredentials((state) => state.setAccessKey);
  const setProviderKeys = useCredentials((state) => state.setProviderKeys);
  const [accessKey, setKey] = useState("");
  const [keys, setKeys] = useState<ProviderKeysIn>({});
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = accessKey.trim();
    if (trimmed === "") {
      setError("Enter the access key for this server.");
      return;
    }
    setProviderKeys(keys);
    setAccessKey(trimmed);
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
          />
        </label>
        {error ? (
          <p id="access-error" role="alert" className="text-dense text-danger-text">
            {error}
          </p>
        ) : null}

        <fieldset className="flex flex-col gap-3 rounded-panel border border-border p-4">
          <legend className="px-1 text-ui font-medium">Provider keys (optional)</legend>
          <p className="text-dense text-fg-muted">
            A run that needs a missing key stops before any call and names the key.{" "}
            {KEYS_NOTE}.
          </p>
          {PROVIDER_FIELDS.map((field) => (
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
                onChange={(event) => setKeys({ ...keys, [field.key]: event.target.value })}
              />
            </label>
          ))}
        </fieldset>

        <Button variant="primary" type="submit" className="self-start">
          Continue
        </Button>
      </form>
    </main>
  );
}
