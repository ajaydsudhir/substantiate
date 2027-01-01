import { SlidersHorizontal } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Checkbox";
import { PopoverContent, PopoverRoot, PopoverTrigger } from "../../components/ui/Popover";
import { Select } from "../../components/ui/Select";
import { SpeedMode } from "./SpeedMode";
import type { AskOptions } from "../../lib/ask-body";

interface OptionsPopoverProps {
  options: AskOptions;
  onChange: (next: AskOptions) => void;
}

/** The only place options live. Each option has one sentence of consequence (frontend plan 7.4). */
export function OptionsPopover({ options, onChange }: OptionsPopoverProps) {
  return (
    <PopoverRoot>
      <PopoverTrigger asChild>
        <Button variant="ghost" aria-label="Question options">
          <SlidersHorizontal className="size-4" aria-hidden="true" />
          Options
        </Button>
      </PopoverTrigger>
      <PopoverContent className="flex flex-col gap-4">
        <SpeedMode
          value={options.mode}
          onChange={(mode) => onChange({ ...options, mode })}
        />
        <div className="flex flex-col gap-1">
          <Checkbox
            label="Review conflicts"
            disabled={options.mode === "fast"}
            checked={options.review}
            onChange={(event) => onChange({ ...options, review: event.target.checked })}
          />
          <p className="pl-6 text-dense text-fg-muted">
            The run pauses when sources conflict, so you choose which evidence to use.
          </p>
        </div>
        <div className="flex flex-col gap-1">
          <Checkbox
            label="Review before answer"
            disabled={options.mode === "fast"}
            checked={options.reviewBeforeAnswer}
            onChange={(event) =>
              onChange({ ...options, reviewBeforeAnswer: event.target.checked })
            }
          />
          <p className="pl-6 text-dense text-fg-muted">
            The run pauses before the answer is written, so you can check the evidence
            first.
          </p>
        </div>
        <div className="flex flex-col gap-1">
          <Checkbox
            label="Low-cost mode"
            checked={options.lowCost}
            onChange={(event) => onChange({ ...options, lowCost: event.target.checked })}
          />
          <p className="pl-6 text-dense text-fg-muted">
            Uses cheaper models. Answers can be thinner when evidence is thin.
          </p>
        </div>
        <div className="flex flex-col gap-1">
          <label
            htmlFor="source-select"
            className="flex items-center gap-2 text-ui text-fg"
          >
            Source
            <Select
              id="source-select"
              value={options.source}
              onChange={(event) =>
                onChange({ ...options, source: event.target.value as AskOptions["source"] })
              }
            >
              <option value="all">All sources</option>
              <option value="github">GitHub only</option>
            </Select>
          </label>
          <p className="text-dense text-fg-muted">
            GitHub only searches code repositories. Other sources are not listed in this
            version.
          </p>
        </div>
      </PopoverContent>
    </PopoverRoot>
  );
}
