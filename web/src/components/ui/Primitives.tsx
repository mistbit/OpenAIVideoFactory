import React, { useEffect } from "react";
import { Sparkles, X } from "lucide-react";
import { cn } from "../../lib/format";

type ButtonVariant = "primary" | "secondary" | "mono" | "ghost" | "bili" | "danger";
type ButtonSize = "sm" | "md" | "lg";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  pill?: boolean;
}

export function Button({
  variant = "secondary",
  size = "md",
  pill = false,
  className,
  type = "button",
  children,
  ...rest
}: ButtonProps) {
  const variantCls: Record<ButtonVariant, string> = {
    primary:
      "bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)] shadow-[0_1px_2px_rgba(0,0,0,0.12)]",
    secondary:
      "bg-[var(--surface-sub)] text-[var(--ink)] border border-[var(--edge-strong)] hover:bg-[var(--surface-hover)]",
    mono: "bg-[var(--mono-btn-bg)] text-[var(--mono-btn-ink)] hover:bg-[var(--mono-btn-hover)] shadow-[0_1px_3px_rgba(0,0,0,0.15)]",
    ghost: "bg-transparent text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
    bili: "bg-[var(--bili)] text-white hover:bg-[var(--bili-hover)] shadow-[0_1px_3px_rgba(229,77,123,0.28)]",
    danger: "bg-[var(--red)] text-white hover:bg-[var(--red-hover)]",
  };

  const sizeCls: Record<ButtonSize, string> = {
    sm: "h-7 px-2.5 text-[12px] gap-1.5",
    md: "h-8 px-3 text-[12.5px] gap-1.5",
    lg: "h-9 px-4 text-[13px] gap-2",
  };

  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center whitespace-nowrap font-semibold transition active:scale-[0.98] disabled:opacity-45 disabled:active:scale-100",
        pill ? "rounded-full" : "rounded-[10px]",
        variantCls[variant],
        sizeCls[size],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Card({
  className,
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("apple-card", className)} {...rest}>
      {children}
    </div>
  );
}

export function Subcard({
  className,
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("apple-subcard", className)} {...rest}>
      {children}
    </div>
  );
}

export type PillTone = "neutral" | "ready" | "working" | "dirty" | "error" | "indigo";

export function StatusPill({
  tone = "neutral",
  className,
  children,
}: {
  tone?: PillTone;
  className?: string;
  children: React.ReactNode;
}) {
  const toneCls: Record<PillTone, string> = {
    neutral: "bg-[var(--surface-sub)] text-[var(--muted)] border border-[var(--edge)]",
    ready: "bg-[var(--green-soft)] text-[var(--green)] border border-transparent",
    working: "bg-[var(--accent-soft)] text-[var(--accent-text)] border border-transparent",
    dirty: "bg-[var(--amber-soft)] text-[var(--amber)] border border-transparent",
    error: "bg-[var(--red-soft)] text-[var(--red)] border border-transparent",
    indigo: "bg-[var(--indigo-soft)] text-[var(--indigo)] border border-transparent",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold whitespace-nowrap",
        toneCls[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export interface SegmentedOption<T extends string> {
  value: T;
  label: React.ReactNode;
  disabled?: boolean;
}

export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
  ariaLabel,
  className,
}: {
  value: T;
  onChange: (next: T) => void;
  options: SegmentedOption<T>[];
  ariaLabel?: string;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        "inline-flex items-center gap-0.5 rounded-[10px] bg-[var(--seg-track)] p-0.5",
        className,
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            disabled={opt.disabled}
            onClick={() => onChange(opt.value)}
            className={cn(
              "rounded-[8px] px-3 py-1 text-[12px] whitespace-nowrap transition",
              active
                ? "bg-[var(--seg-active)] font-semibold text-[var(--ink)] shadow-[var(--seg-shadow)]"
                : "font-medium text-[var(--muted)] hover:text-[var(--ink)]",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  disabled,
  id,
  ariaLabel,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
  id?: string;
  ariaLabel?: string;
}) {
  return (
    <input
      id={id}
      type="checkbox"
      role="switch"
      aria-label={ariaLabel}
      checked={checked}
      disabled={disabled}
      onChange={(e) => onChange(e.target.checked)}
      className="cue-switch"
    />
  );
}

export function SlideDrawer({
  open,
  onClose,
  title,
  subtitle,
  badge,
  headerActions,
  footer,
  width = "md",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  badge?: React.ReactNode;
  headerActions?: React.ReactNode;
  footer?: React.ReactNode;
  width?: "sm" | "md" | "lg" | "xl";
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const widthMap = {
    sm: "max-w-[460px]",
    md: "max-w-[580px]",
    lg: "max-w-[700px]",
    xl: "max-w-[820px]",
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/38 backdrop-blur-[4px]"
      role="dialog"
      aria-modal="true"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className={cn(
          "apple-fade flex h-full w-full flex-col border-l border-[var(--edge-strong)] bg-[var(--surface)] shadow-[var(--shadow-drawer)]",
          widthMap[width],
        )}
      >
        <div className="flex items-start justify-between gap-3 border-b border-[var(--edge)] bg-[var(--surface-elevated)] px-5 py-4">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[16px] font-bold tracking-[-0.018em] text-[var(--ink)]">
                {title}
              </h2>
              {badge}
            </div>
            {subtitle && (
              <p className="mt-0.5 text-[12.5px] text-[var(--muted)]">{subtitle}</p>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {headerActions}
            <button
              type="button"
              onClick={onClose}
              aria-label="关闭抽屉"
              className="inline-flex h-8 w-8 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>

        {footer && (
          <div className="flex items-center justify-between gap-3 border-t border-[var(--edge)] bg-[var(--surface-elevated)] px-5 py-3.5">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  maxWidth = "max-w-[520px]",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  maxWidth?: string;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/45 p-4 backdrop-blur-[6px]"
      role="dialog"
      aria-modal="true"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className={cn("apple-card apple-fade w-full overflow-hidden", maxWidth)}>
        {title && (
          <div className="flex items-center justify-between border-b border-[var(--edge)] px-5 py-3.5">
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">{title}</h3>
            <button
              type="button"
              onClick={onClose}
              aria-label="关闭弹窗"
              className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  state,
  onResolve,
}: {
  state: {
    open: boolean;
    title: string;
    description: string;
    confirmLabel: string;
    destructive?: boolean;
  };
  onResolve: (accepted: boolean) => void;
}) {
  if (!state.open) return null;
  return (
    <Modal open={state.open} onClose={() => onResolve(false)} maxWidth="max-w-[400px]">
      <div className="p-5">
        <h3 className="text-[16px] font-bold text-[var(--ink)]">{state.title}</h3>
        <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--muted)]">
          {state.description}
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" pill onClick={() => onResolve(false)}>
            取消
          </Button>
          <Button
            variant={state.destructive ? "danger" : "primary"}
            pill
            onClick={() => onResolve(true)}
          >
            {state.confirmLabel}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function ToastHost({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className="apple-fade fixed bottom-6 right-6 z-[80] flex max-w-[380px] items-center gap-2 rounded-full bg-[var(--toast-bg)] px-4 py-2.5 text-[13px] font-semibold text-[var(--toast-ink)] shadow-[var(--shadow-toast)]"
    >
      <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]" />
      <span className="truncate">{message}</span>
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label?: React.ReactNode;
  hint?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {label && (
        <label className="text-[12px] font-semibold text-[var(--muted)]">{label}</label>
      )}
      {children}
      {hint && <p className="text-[11.5px] leading-snug text-[var(--muted)]">{hint}</p>}
    </div>
  );
}
