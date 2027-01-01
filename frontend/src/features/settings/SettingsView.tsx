import { useState, type FormEvent } from "react";
import { useSourceStatus } from "../../api/queries";
import type { ProviderKeysIn } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Checkbox";
import { Input } from "../../components/ui/Input";
import { Select } from "../../components/ui/Select";
import { SpeedMode } from "../composer/SpeedMode";
import { KEY_STATUS, KEYS_NOTE } from "../../copy/strings";
import type { AskOptions } from "../../lib/ask-body";
import { baseKeyState, type BaseKeyState } from "../../lib/key-status";
import { PROVIDER_FIELDS } from "../../lib/provider-keys";
import { useCredentials } from "../../state/credentials";
import { usePreferences } from "../../state/preferences";
import { useTheme, type ThemeMode } from "../../state/theme";

/** Access, provider keys for each run, and the default options (frontend plan 5.2). */
export function SettingsView({ onBack }: { onBack: () => void }) {
  const accessKey = useCredentials((state) => state.accessKey);
  const savedKeys = useCredentials((state) => state.providerKeys);
  const setProviderKeys = useCredentials((state) => state.setProviderKeys);
  const clear = useCredentials((state) => state.clear);
  const defaults = usePreferences((state) => state.defaults);
  const setDefaults = usePreferences((state) => state.setDefaults);
  const theme = useTheme((state) => state.mode);
  const setTheme = useTheme((state) => state.setMode);
  const [keys, setKeys] = useState<ProviderKeysIn>(savedKeys);
  const [saved, setSaved] = useState(false);
  const serverKeys = useSourceStatus();

  function saveKeys(event: FormEvent) {
    event.preventDefault();
    const trimmed = Object.fromEntries(
      Object.entries(keys).map(([name, value]) => [name, (value ?? "").trim()]),
    ) as ProviderKeysIn;
    setProviderKeys(trimmed);
    setKeys(trimmed);
    setSaved(true);
  }

  return (
    <div className="flex flex-col gap-8 pb-8">
      <div>
        <Button variant="ghost" onClick={onBack}>
          Back to conversation
        </Button>
      </div>
      <h2 className="text-section font-medium">Settings</h2>

      <section aria-label="Access" className="flex flex-col gap-2">
        <h3 className="text-ui font-medium">Access</h3>
        <p className="text-dense text-fg-muted">
          {accessKey ? "The access key is set for this tab only." : "No access key is set."}
        </p>
        <div>
          <Button onClick={clear} disabled={!accessKey}>
            Sign out and clear keys
          </Button>
        </div>
      </section>

      <section aria-label="Key status" className="flex flex-col gap-3">
        <h3 className="text-ui font-medium">{KEY_STATUS.heading}</h3>
        <p className="text-dense text-fg-muted">{KEY_STATUS.note}</p>
        {serverKeys.isPending && (
          <p className="text-dense text-fg-muted">{KEY_STATUS.checking}</p>
        )}
        {serverKeys.isError && (
          <p role="alert" className="text-dense">
            {KEY_STATUS.unavailable}
          </p>
        )}
        {serverKeys.data && (
          <>
            <h4 className="text-ui font-medium">{KEY_STATUS.base}</h4>
            <ul className="flex flex-col gap-1 text-dense">
              {serverKeys.data.base.map((row) => (
                <li key={row.variable}>
                  {row.variable}:{" "}
                  {baseLabel(baseKeyState(row.variable, row.configured, savedKeys))}
                </li>
              ))}
            </ul>
            <h4 className="text-ui font-medium">{KEY_STATUS.addOns}</h4>
            <ul className="flex flex-col gap-1 text-dense">
              {serverKeys.data.add_ons.map((row) => (
                <li key={row.variable}>
                  {row.variable}
                  {row.domain ? ` (${row.domain})` : ""}:{" "}
                  {row.configured ? KEY_STATUS.on : KEY_STATUS.off}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section aria-label="Provider keys" className="flex flex-col gap-3">
        <h3 className="text-ui font-medium">Provider keys for each run</h3>
        <p className="text-dense text-fg-muted">
          {KEYS_NOTE}. A key is sent with each run and is never stored on the server.
        </p>
        <form
          onSubmit={saveKeys}
          className="flex flex-col gap-3"
          aria-label="Provider keys form"
        >
          {PROVIDER_FIELDS.map((field) => (
            <label key={field.key} className="flex flex-col gap-1 text-dense">
              {field.label}
              <Input
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={keys[field.key] ?? ""}
                onChange={(event) => {
                  setSaved(false);
                  setKeys({ ...keys, [field.key]: event.target.value });
                }}
              />
            </label>
          ))}
          <div className="flex items-center gap-3">
            <Button type="submit" variant="primary">
              Save keys
            </Button>
            <span role="status" className="text-dense text-fg-muted">
              {saved ? "Saved for this tab" : ""}
            </span>
          </div>
        </form>
      </section>

      <section aria-label="Appearance" className="flex flex-col gap-2">
        <h3 className="text-ui font-medium">Appearance</h3>
        <label htmlFor="theme-select" className="flex items-center gap-2 text-ui">
          Theme
          <Select
            id="theme-select"
            value={theme}
            onChange={(event) => setTheme(event.target.value as ThemeMode)}
          >
            <option value="system">Follow the system</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </Select>
        </label>
      </section>

      <section aria-label="Default options" className="flex flex-col gap-3">
        <h3 className="text-ui font-medium">Default options</h3>
        <p className="text-dense text-fg-muted">
          These start every new question. Each question can still change them in its
          options.
        </p>
        <Checkbox
          label="Review conflicts"
          checked={defaults.review}
          onChange={(event) => setDefaults({ ...defaults, review: event.target.checked })}
        />
        <Checkbox
          label="Review before answer"
          checked={defaults.reviewBeforeAnswer}
          onChange={(event) =>
            setDefaults({ ...defaults, reviewBeforeAnswer: event.target.checked })
          }
        />
        <Checkbox
          label="Low-cost mode"
          checked={defaults.lowCost}
          onChange={(event) => setDefaults({ ...defaults, lowCost: event.target.checked })}
        />
        <SpeedMode
          value={defaults.mode}
          onChange={(mode) => setDefaults({ ...defaults, mode })}
        />
        <label htmlFor="default-source" className="flex items-center gap-2 text-ui">
          Source
          <Select
            id="default-source"
            value={defaults.source}
            onChange={(event) =>
              setDefaults({
                ...defaults,
                source: event.target.value as AskOptions["source"],
              })
            }
          >
            <option value="all">All sources</option>
            <option value="github">GitHub only</option>
          </Select>
        </label>
      </section>
    </div>
  );
}

function baseLabel(state: BaseKeyState): string {
  if (state === "tab") return KEY_STATUS.tab;
  if (state === "server") return KEY_STATUS.server;
  return KEY_STATUS.missing;
}
