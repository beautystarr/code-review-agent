/**
 * Minimal shadcn/ui-style primitives.
 *
 * The full shadcn CLI pulls in radix-ui surfaces we don't need yet
 * (dropdown, dialog, etc.). These are the same Tailwind composition
 * patterns shadcn emits, kept inline to avoid the extra deps until a
 * future task actually needs them.
 */
import * as React from "react";
import { cn } from "@/lib/cn";

export const Card = React.forwardRef<
  HTMLDivElement,
  React.HTMLAttributes<HTMLDivElement>
>(({ className, ...props }, ref) => (
  <div
    ref={ref}
    className={cn(
      "rounded-lg border border-slate-800 bg-slate-900/60 shadow-sm",
      className,
    )}
    {...props}
  />
));
Card.displayName = "Card";

export const CardHeader = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn("flex flex-col gap-1 px-4 pt-4 pb-2", className)}
    {...props}
  />
);

export const CardTitle = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLHeadingElement>) => (
  <h3
    className={cn(
      "text-sm font-semibold tracking-tight text-slate-100",
      className,
    )}
    {...props}
  />
);

export const CardContent = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn("px-4 pb-4 text-sm text-slate-300", className)} {...props} />
);

export const Button = React.forwardRef<
  HTMLButtonElement,
  React.ButtonHTMLAttributes<HTMLButtonElement>
>(({ className, disabled, ...props }, ref) => (
  <button
    ref={ref}
    disabled={disabled}
    className={cn(
      "inline-flex items-center justify-center rounded-md px-4 py-2 text-sm font-medium transition",
      "bg-blue-600 text-white hover:bg-blue-500",
      "disabled:cursor-not-allowed disabled:opacity-50",
      "focus:outline-none focus:ring-2 focus:ring-blue-400 focus:ring-offset-2 focus:ring-offset-slate-950",
      className,
    )}
    {...props}
  />
));
Button.displayName = "Button";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    spellCheck={false}
    className={cn(
      "w-full rounded-md border border-slate-800 bg-slate-950/80 p-3",
      "font-mono text-xs leading-relaxed text-slate-200 placeholder:text-slate-500",
      "focus:outline-none focus:ring-2 focus:ring-blue-400",
      className,
    )}
    {...props}
  />
));
Textarea.displayName = "Textarea";

type BadgeTone = "neutral" | "info" | "success" | "danger" | "warning";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-slate-700/50 text-slate-300 border-slate-600",
  info: "bg-blue-500/15 text-blue-300 border-blue-500/30",
  success: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  danger: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  warning: "bg-amber-500/15 text-amber-300 border-amber-500/30",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
}

export const Badge = ({ tone = "neutral", className, ...props }: BadgeProps) => (
  <span
    className={cn(
      "inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium",
      TONE_CLASSES[tone],
      className,
    )}
    {...props}
  />
);
