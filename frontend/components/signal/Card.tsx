import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/utils";

type Variant = "outlined" | "elevated" | "tinted" | "dark";

const VARIANTS: Record<Variant, string> = {
  // Elevation is declared once: a hairline border, or a soft shadow, never both.
  outlined: "border border-line bg-surface text-ink",
  elevated: "bg-surface text-ink shadow-md",
  tinted: "bg-surface-2 text-ink",
  dark: "panel-dark border border-white/10 shadow-lg",
};

/** A surface that holds one job: a figure, a table, a panel of evidence. */
export function Card({
  variant = "outlined",
  interactive = false,
  className,
  ...props
}: HTMLAttributes<HTMLDivElement> & { variant?: Variant; interactive?: boolean }) {
  return (
    <div
      data-slot="card"
      className={cn(
        "min-w-0 rounded-lg",
        VARIANTS[variant],
        interactive &&
          "transition-[border-color,box-shadow] duration-150 ease-out hover:border-line-3 hover:shadow-md focus-within:border-line-3",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div data-slot="card-header" className={cn("flex flex-wrap items-start justify-between gap-x-6 gap-y-3 px-5 pt-5", className)} {...props} />;
}

export function CardTitle({
  as: Tag = "h2",
  className,
  children,
}: {
  as?: "h1" | "h2" | "h3" | "h4";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Tag className={cn("font-display text-lg font-semibold leading-6 tracking-[-0.01em] text-ink", className)}>
      {children}
    </Tag>
  );
}

export function CardDescription({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("mt-1 max-w-prose text-sm leading-relaxed text-ink-3", className)} {...props} />;
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div data-slot="card-body" className={cn("px-5 pb-5", className)} {...props} />;
}

/** A plain rule between parts of a card. */
export function CardRule({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn("mx-5 my-4 h-px bg-line", className)} />;
}
