import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

/**
 * The three button types of the design system, plus the dark-surface and destructive variants.
 * `primary` is filled Signal Teal and appears once per view; `secondary` is the neutral bordered action;
 * `tertiary` is text-only. The gradient and its shadow live in globals.css (`.btn-primary`).
 */
const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center gap-2 rounded-md border border-transparent font-sans font-semibold whitespace-nowrap outline-none select-none transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-out focus-visible:ring-2 focus-visible:ring-teal-500/50 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas active:translate-y-px disabled:pointer-events-none disabled:opacity-55 aria-busy:pointer-events-none [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        primary: "btn-primary text-white",
        secondary:
          "border-line-3 bg-surface text-ink hover:border-ink-3 hover:bg-canvas aria-expanded:bg-canvas",
        tertiary: "text-teal-700 hover:bg-teal-50 hover:text-teal-800 aria-expanded:bg-teal-50",
        "tertiary-neutral": "text-ink-2 hover:bg-surface-2 hover:text-ink aria-expanded:bg-surface-2",
        // For dark panels and the hero: readable on Midnight Navy without a second filled colour competing with `primary`.
        "on-dark": "border-white/20 bg-white/[0.06] text-paper hover:border-white/40 hover:bg-white/[0.12]",
        "tertiary-on-dark": "text-teal-200 hover:bg-white/[0.08] hover:text-white",
        danger: "border-danger bg-danger text-white hover:border-danger-tint hover:bg-danger-tint hover:text-danger",
        "danger-ghost": "text-danger hover:bg-danger-tint",
        link: "text-teal-700 underline-offset-4 hover:underline",
      },
      size: {
        sm: "h-9 gap-1.5 px-3.5 text-[13px] has-data-[icon=inline-end]:pr-3 has-data-[icon=inline-start]:pl-3",
        md: "h-10 gap-2 px-4 text-sm has-data-[icon=inline-end]:pr-3.5 has-data-[icon=inline-start]:pl-3.5",
        lg: "h-11 gap-2 px-5 text-[15px] has-data-[icon=inline-end]:pr-4 has-data-[icon=inline-start]:pl-4",
        icon: "size-10",
        "icon-sm": "size-9",
      },
    },
    defaultVariants: {
      variant: "primary",
      size: "md",
    },
  }
)

function Button({
  className,
  variant = "primary",
  size = "md",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
