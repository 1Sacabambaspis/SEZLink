import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * A labelled form control. The control is associated by `htmlFor`, not by wrapping, so that a source reference or
 * a confirmation note can sit beside the label without becoming part of the label's accessible name.
 */
export function Field({
  label,
  htmlFor,
  required,
  hint,
  error,
  aside,
  children,
  className,
}: {
  label: ReactNode;
  htmlFor?: string;
  required?: boolean;
  hint?: ReactNode;
  error?: ReactNode;
  /** Something that belongs beside the label: where a confirmed value came from. */
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0 space-y-1.5", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <label htmlFor={htmlFor} className="text-sm font-medium text-ink">
          {label}
          {required && (
            <span aria-hidden="true" className="ml-1 text-teal-700">
              *
            </span>
          )}
        </label>
        {aside}
      </div>
      {children}
      {error ? (
        <p role="alert" className="text-[13px] leading-snug text-danger">
          {error}
        </p>
      ) : (
        hint && <p className="text-[13px] leading-snug text-ink-3">{hint}</p>
      )}
    </div>
  );
}
