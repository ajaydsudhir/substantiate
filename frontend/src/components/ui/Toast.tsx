import * as RadixToast from "@radix-ui/react-toast";
import type { ReactNode } from "react";

/** Wrap the app once. Toasts announce through a live region that Radix manages. */
export function ToastProvider({ children }: { children: ReactNode }) {
  return (
    <RadixToast.Provider swipeDirection="right">
      {children}
      <RadixToast.Viewport className="fixed right-4 bottom-4 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2 outline-none" />
    </RadixToast.Provider>
  );
}

export interface ToastProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
}

export function Toast({ open, onOpenChange, title, description }: ToastProps) {
  return (
    <RadixToast.Root
      open={open}
      onOpenChange={onOpenChange}
      className="rounded-panel border border-border bg-raised p-3 text-ui text-fg shadow-float"
    >
      <RadixToast.Title className="font-medium">{title}</RadixToast.Title>
      {description ? (
        <RadixToast.Description className="text-fg-muted">
          {description}
        </RadixToast.Description>
      ) : null}
      <RadixToast.Close className="mt-2 text-fg-muted underline">Dismiss</RadixToast.Close>
    </RadixToast.Root>
  );
}
