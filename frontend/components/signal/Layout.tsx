import type { HTMLAttributes, ReactNode } from "react";
import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/signal/Card";
import { describeError, type ApiError } from "@/lib/api";

/** A loading placeholder in the shape of what will arrive. Nothing spins. */
export function Skeleton({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div aria-hidden="true" className={cn("skeleton", className)} {...props} />;
}

/** A heading and a few lines, for a block that is still loading. */
export function SkeletonBlock({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn("space-y-3", className)} aria-hidden="true">
      <Skeleton className="h-5 w-2/5" />
      <Skeleton className="h-3 w-4/5" />
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} className="h-3" style={{ width: `${[100, 92, 96, 84, 88][i % 5]}%` }} />
      ))}
    </div>
  );
}

/** What a page looks like while its data is on its way: the header, a row of figures, then two panels. */
export function PageSkeleton({ figures = 4 }: { figures?: number }) {
  return (
    <div className="space-y-6" role="status" aria-label="Loading">
      <span className="sr-only">Loading…</span>
      <div className="flex flex-wrap items-end justify-between gap-6">
        <SkeletonBlock lines={1} className="w-full max-w-xl" />
        <Skeleton className="h-10 w-44 rounded-md" />
      </div>
      <div className="grid gap-4" style={{ gridTemplateColumns: `repeat(${figures}, minmax(0, 1fr))` }}>
        {Array.from({ length: figures }).map((_, i) => (
          <Skeleton key={i} className="h-24 rounded-lg" />
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-12">
        <Skeleton className="h-72 rounded-lg lg:col-span-7" />
        <Skeleton className="h-72 rounded-lg lg:col-span-5" />
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  meta,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  /** The page's one primary action first, then its secondary actions. */
  actions?: ReactNode;
  meta?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("flex flex-wrap items-end justify-between gap-x-8 gap-y-4", className)}>
      <div className="min-w-0 max-w-2xl">
        <h1 className="font-display text-page font-semibold text-ink">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-ink-3 sm:text-body">{description}</p>}
        {meta && <div className="mt-3 flex flex-wrap items-center gap-2">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </header>
  );
}

type NoticeTone = "info" | "success" | "warning" | "danger";

const NOTICE: Record<NoticeTone, { box: string; icon: string; Icon: typeof Info }> = {
  info: { box: "border-info/25 bg-info-tint", icon: "text-info", Icon: Info },
  success: { box: "border-success/25 bg-success-tint", icon: "text-success", Icon: CircleCheck },
  warning: { box: "border-warning/30 bg-warning-tint", icon: "text-warning", Icon: TriangleAlert },
  danger: { box: "border-danger/25 bg-danger-tint", icon: "text-danger", Icon: CircleAlert },
};

/** Something the reader must know before going on: what happened, what it means, and what to do. A full border and a tint, never a bar down one side. */
export function Notice({
  tone = "info",
  title,
  children,
  action,
  role,
  className,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
  role?: "alert" | "status" | "note";
  className?: string;
}) {
  const style = NOTICE[tone];
  const Icon = style.Icon;
  return (
    <div role={role} className={cn("flex gap-3 rounded-lg border p-4 text-sm", style.box, className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", style.icon)} aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-1">
        {title && <p className="font-semibold text-ink">{title}</p>}
        <div className="leading-relaxed text-ink-2">{children}</div>
        {action && <div className="pt-1">{action}</div>}
      </div>
    </div>
  );
}

/** Where nothing is there yet: says what this place is for and how to start. */
export function EmptyState({
  icon: Icon = Info,
  title,
  children,
  action,
  className,
}: {
  icon?: typeof Info;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center rounded-lg border border-dashed border-line-3 bg-surface px-6 py-10 text-center", className)}>
      <span className="flex size-11 items-center justify-center rounded-full bg-teal-50 text-teal-700">
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <h3 className="mt-4 font-display text-base font-semibold text-ink">{title}</h3>
      {children && <p className="mt-1 max-w-md text-sm leading-relaxed text-ink-3">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** A failed request: what went wrong in plain words, with the way forward. */
export function ErrorState({
  title = "This could not be loaded",
  message,
  hint,
  onRetry,
  className,
}: {
  title?: string;
  /** What happened, for the person using the workspace. */
  message: string;
  /** How to fix it, for whoever runs the installation. Shown only when opened. */
  hint?: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <Notice tone="danger" title={title} className={className} role="alert">
      <p>{message}</p>
      {hint && (
        <details className="mt-2 text-ink-3">
          <summary className="cursor-pointer text-xs font-medium">Technical detail</summary>
          <p className="mt-1 font-mono text-xs">{hint}</p>
        </details>
      )}
      {onRetry && (
        <Button variant="secondary" size="sm" className="mt-2" onClick={onRetry}>
          Try again
        </Button>
      )}
    </Notice>
  );
}

/** A request that failed, worded for the person using the workspace, with the technical cause behind a disclosure. */
export function LoadError({
  error,
  title,
  fallback = "Its figures did not arrive. Try again in a moment.",
  onRetry,
  className,
}: {
  error: ApiError | null;
  title: string;
  /** What to say when the service gave no message of its own. */
  fallback?: string;
  onRetry?: () => void;
  className?: string;
}) {
  const described = describeError(error, { title, message: fallback });
  return <ErrorState title={described.title} message={described.message} hint={described.hint} onRetry={onRetry} className={className} />;
}

/** A titled part of a page, with one line saying what it is for and its one way out. */
export function SectionHeading({
  id,
  title,
  as: Tag = "h2",
  description,
  action,
  className,
}: {
  id?: string;
  title: ReactNode;
  as?: "h2" | "h3";
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-x-6 gap-y-2", className)}>
      <div className="min-w-0">
        <Tag id={id} className="font-display text-xl font-semibold leading-7 tracking-[-0.01em] text-ink">{title}</Tag>
        {description && <p className="mt-0.5 max-w-2xl text-sm leading-relaxed text-ink-3">{description}</p>}
      </div>
      {action}
    </div>
  );
}

/** A compact indicator: one figure, its unit, and a line saying what it rests on. Never more than a row of four. */
export function Kpi({
  label,
  value,
  unit,
  hint,
  bar,
  tone,
  className,
}: {
  label: string;
  value: ReactNode;
  unit?: ReactNode;
  hint?: ReactNode;
  bar?: ReactNode;
  tone?: "default" | "success" | "warning" | "danger";
  className?: string;
}) {
  const number = { default: "text-ink", success: "text-success", warning: "text-warning", danger: "text-danger" }[tone ?? "default"];
  return (
    <Card className={cn("flex flex-col gap-1 px-4 py-4", className)}>
      <p className="text-[13px] font-medium text-ink-3">{label}</p>
      <p className="flex flex-wrap items-baseline gap-x-1.5">
        <span className={cn("tnum font-display text-[28px] leading-8 font-semibold tracking-[-0.02em]", number)}>{value}</span>
        {unit && <span className="text-[13px] text-ink-3">{unit}</span>}
      </p>
      {bar && <div className="pt-1.5">{bar}</div>}
      {/* What the figure rests on. A whole sentence, never cut off with an ellipsis: it wraps to a second line. */}
      {hint && <p className="mt-auto text-xs leading-snug text-ink-3">{hint}</p>}
    </Card>
  );
}
