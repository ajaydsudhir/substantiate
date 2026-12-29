import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../../src/components/ui/Button";
import { Checkbox } from "../../src/components/ui/Checkbox";
import { Chip } from "../../src/components/ui/Chip";
import { DialogContent, DialogRoot, DialogTrigger } from "../../src/components/ui/Dialog";
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRoot,
  DropdownMenuTrigger,
} from "../../src/components/ui/DropdownMenu";
import { IconButton } from "../../src/components/ui/IconButton";
import {
  PopoverContent,
  PopoverRoot,
  PopoverTrigger,
} from "../../src/components/ui/Popover";
import { Switch } from "../../src/components/ui/Switch";
import { TabsContent, TabsList, TabsRoot, TabsTrigger } from "../../src/components/ui/Tabs";
import { Tooltip } from "../../src/components/ui/Tooltip";

describe("keyboard operation", () => {
  it("Button activates with Enter and Space, and does not submit a form", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Ask</Button>);
    await user.tab();
    expect(screen.getByRole("button", { name: "Ask" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: "Ask" })).toHaveAttribute("type", "button");
  });

  it("IconButton has its label as the accessible name", () => {
    render(<IconButton label="Open evidence" icon={<span aria-hidden="true">i</span>} />);
    expect(screen.getByRole("button", { name: "Open evidence" })).toBeInTheDocument();
  });

  it("Switch and Checkbox toggle with Space", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Switch label="Low-cost mode" />
        <Checkbox label="Review conflicts" />
      </>,
    );
    await user.tab();
    await user.keyboard(" ");
    expect(screen.getByRole("switch", { name: "Low-cost mode" })).toBeChecked();
    await user.tab();
    await user.keyboard(" ");
    expect(screen.getByRole("checkbox", { name: "Review conflicts" })).toBeChecked();
  });

  it("Chip removes itself with Enter on its remove button", async () => {
    const user = userEvent.setup();
    const onRemove = vi.fn();
    render(<Chip onRemove={onRemove}>Low-cost</Chip>);
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onRemove).toHaveBeenCalledOnce();
  });

  it("Tabs move between triggers with arrow keys", async () => {
    const user = userEvent.setup();
    render(
      <TabsRoot defaultValue="evidence">
        <TabsList label="Panel">
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
          <TabsTrigger value="sources">Sources</TabsTrigger>
        </TabsList>
        <TabsContent value="evidence">evidence body</TabsContent>
        <TabsContent value="sources">sources body</TabsContent>
      </TabsRoot>,
    );
    await user.tab();
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Sources" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Sources" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("Dialog closes on Escape and returns focus to its trigger", async () => {
    const user = userEvent.setup();
    render(
      <DialogRoot>
        <DialogTrigger asChild>
          <Button>Open</Button>
        </DialogTrigger>
        <DialogContent title="Confirm sufficient">
          <Button>Confirm</Button>
        </DialogContent>
      </DialogRoot>,
    );
    const trigger = screen.getByRole("button", { name: "Open" });
    await user.click(trigger);
    expect(
      await screen.findByRole("dialog", { name: "Confirm sufficient" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(trigger).toHaveFocus();
  });

  it("Popover closes on Escape and returns focus to its trigger", async () => {
    const user = userEvent.setup();
    render(
      <PopoverRoot>
        <PopoverTrigger asChild>
          <Button>Options</Button>
        </PopoverTrigger>
        <PopoverContent>
          <p>Review conflicts</p>
        </PopoverContent>
      </PopoverRoot>,
    );
    const trigger = screen.getByRole("button", { name: "Options" });
    await user.click(trigger);
    expect(await screen.findByText("Review conflicts")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByText("Review conflicts")).not.toBeInTheDocument(),
    );
    expect(trigger).toHaveFocus();
  });

  it("DropdownMenu moves through items with arrows and selects with Enter", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <DropdownMenuRoot>
        <DropdownMenuTrigger asChild>
          <Button>More</Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuItem>Copy</DropdownMenuItem>
          <DropdownMenuItem onSelect={onSelect}>Export</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenuRoot>,
    );
    const trigger = screen.getByRole("button", { name: "More" });
    trigger.focus();
    await user.keyboard("{Enter}");
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it("Tooltip shows its text on keyboard focus", async () => {
    const user = userEvent.setup();
    render(
      <Tooltip content="Not available in v1.0: the API has no upload route.">
        <Button>Attach</Button>
      </Tooltip>,
    );
    await user.tab();
    expect(screen.getByRole("button", { name: "Attach" })).toHaveFocus();
    expect(
      (await screen.findAllByText("Not available in v1.0: the API has no upload route."))
        .length,
    ).toBeGreaterThan(0);
  });

  it("controlled state updates from keyboard input", async () => {
    const user = userEvent.setup();
    function Harness() {
      const [on, setOn] = useState(false);
      return (
        <Switch label="Low-cost" checked={on} onChange={(e) => setOn(e.target.checked)} />
      );
    }
    render(<Harness />);
    await user.tab();
    await user.keyboard(" ");
    expect(screen.getByRole("switch", { name: "Low-cost" })).toBeChecked();
  });
});
