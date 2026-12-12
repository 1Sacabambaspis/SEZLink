"use client";

import { Loader2, Upload } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * A primary button that opens the file chooser: a label around a visually hidden file input, so the control is one
 * real, focusable field. While the file is being read it says so and shows that the request is in flight.
 */
export function UploadButton({
  label,
  busyLabel,
  busy,
  accepts,
  inputLabel,
  disabled,
  onChange,
  variant = "primary",
  size = "lg",
  className,
}: {
  label: string;
  busyLabel: string;
  busy: boolean;
  accepts: string;
  inputLabel: string;
  disabled?: boolean;
  onChange: (event: React.ChangeEvent<HTMLInputElement>) => void;
  variant?: "primary" | "secondary";
  size?: "md" | "lg";
  className?: string;
}) {
  const blocked = busy || disabled;
  return (
    <label
      className={cn(buttonVariants({ variant, size }), "cursor-pointer", blocked && "pointer-events-none opacity-70", className)}
      aria-busy={busy || undefined}
    >
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <Upload className="size-4" aria-hidden="true" />}
      <span>{busy ? busyLabel : label}</span>
      <input type="file" accept={accepts} onChange={onChange} className="sr-only" disabled={blocked} aria-label={inputLabel} />
    </label>
  );
}
