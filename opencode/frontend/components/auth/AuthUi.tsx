"use client";

import type { ComponentType, ReactNode } from "react";
import { AlertCircle, CheckCircle2, Eye, EyeOff, Info } from "lucide-react";

type IconComponent = ComponentType<{ className?: string; strokeWidth?: number }>;

export function TextField({
  id,
  name,
  label,
  icon: Icon,
  type = "text",
  value,
  onChange,
  placeholder,
  autoComplete,
  disabled = false,
  hint,
  error = false,
  labelAside,
  trailing,
  inputMode,
}: {
  id: string;
  name?: string;
  label: string;
  icon: IconComponent;
  type?: "text" | "email" | "password";
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  autoComplete?: string;
  disabled?: boolean;
  hint?: string;
  error?: boolean;
  labelAside?: ReactNode;
  trailing?: ReactNode;
  inputMode?: "text" | "email";
}) {
  const hintId = hint ? `${id}-hint` : undefined;
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between gap-3">
        <label htmlFor={id} className="text-[11.5px] font-bold tracking-[-0.005em] text-ink">
          {label}
        </label>
        {labelAside}
      </div>
      <div className="relative">
        <Icon
          className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-subtle"
          strokeWidth={1.75}
        />
        <input
          id={id}
          name={name ?? id}
          type={type}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          disabled={disabled}
          inputMode={inputMode}
          aria-invalid={error || undefined}
          aria-describedby={hintId}
          className={`h-11 w-full rounded-xl border bg-white pl-10 ${
            trailing ? "pr-11" : "pr-3.5"
          } text-[13px] font-medium text-ink outline-none transition placeholder:font-normal placeholder:text-ink-subtle/75 focus:ring-4 disabled:cursor-not-allowed disabled:bg-canvas/80 disabled:text-ink-muted ${
            error
              ? "border-brick/60 focus:border-brick focus:ring-brick/10"
              : "border-border focus:border-pine/50 focus:ring-pine/10"
          }`}
        />
        {trailing ? <div className="absolute right-2 top-1/2 -translate-y-1/2">{trailing}</div> : null}
      </div>
      {hint ? (
        <p id={hintId} className="mt-1.5 text-[10.5px] leading-relaxed text-ink-subtle">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function PasswordField({
  id,
  label,
  icon,
  value,
  onChange,
  show,
  onToggleShow,
  placeholder,
  autoComplete,
  disabled = false,
  hint,
  labelAside,
  error = false,
}: {
  id: string;
  label: string;
  icon: IconComponent;
  value: string;
  onChange: (value: string) => void;
  show: boolean;
  onToggleShow: () => void;
  placeholder?: string;
  autoComplete?: string;
  disabled?: boolean;
  hint?: string;
  labelAside?: ReactNode;
  error?: boolean;
}) {
  return (
    <TextField
      id={id}
      label={label}
      icon={icon}
      type={show ? "text" : "password"}
      value={value}
      onChange={onChange}
      placeholder={placeholder}
      autoComplete={autoComplete}
      disabled={disabled}
      hint={hint}
      labelAside={labelAside}
      error={error}
      trailing={
        <button
          type="button"
          onClick={onToggleShow}
          disabled={disabled}
          aria-label={show ? "Hide password" : "Show password"}
          aria-pressed={show}
          className="flex h-8 w-8 items-center justify-center rounded-lg text-ink-subtle transition hover:bg-canvas hover:text-petrol focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/30 disabled:opacity-50"
        >
          {show ? <EyeOff className="h-4 w-4" strokeWidth={1.75} /> : <Eye className="h-4 w-4" strokeWidth={1.75} />}
        </button>
      }
    />
  );
}

const BANNER_STYLES: Record<
  "error" | "success" | "info",
  { box: string; icon: IconComponent }
> = {
  error: { box: "border-brick/25 bg-brick-soft text-brick", icon: AlertCircle },
  success: { box: "border-pine/25 bg-pine-soft text-pine", icon: CheckCircle2 },
  info: { box: "border-champagne/70 bg-champagne-soft text-ochre", icon: Info },
};

export function AuthBanner({
  tone,
  title,
  children,
}: {
  tone: "error" | "success" | "info";
  title: string;
  children?: ReactNode;
}) {
  const style = BANNER_STYLES[tone];
  const Icon = style.icon;
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-3 ${style.box}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.9} />
      <div className="min-w-0">
        <p className="text-[12px] font-bold leading-snug">{title}</p>
        {children ? <p className="mt-0.5 text-[11.5px] leading-relaxed opacity-85">{children}</p> : null}
      </div>
    </div>
  );
}
