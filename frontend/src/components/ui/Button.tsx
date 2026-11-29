import { motion, type HTMLMotionProps } from "motion/react";
import { forwardRef, type ReactNode } from "react";

import { cx } from "@/lib/cx";
import { spring } from "@/lib/motion";
import { Icon, type IconName } from "@/components/ui/Icon";

/**
 * Button variants:
 *  - primary: coral, the one action to press on a screen (navy text, 4.52:1).
 *  - secondary: surface with a border.
 *  - ghost: no fill, for toolbars.
 *  - onDark / outlineDark: for the navy bands (hero, app bar, footer).
 */
export type ButtonVariant = "primary" | "secondary" | "ghost" | "onDark" | "outlineDark";
export type ButtonSize = "sm" | "md" | "lg";

const VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-coral text-navy shadow-[0_8px_24px_-8px_rgb(var(--c-coral)/.6)] hover:brightness-105",
  secondary: "border border-line bg-surface text-ink hover:bg-surface-2",
  ghost: "text-ink hover:bg-surface-2",
  onDark: "border border-band-fg/20 text-band-fg hover:bg-band-fg/10",
  outlineDark: "border-[1.5px] border-band-fg/80 text-band-fg hover:bg-band-fg/10",
};
const SIZE: Record<ButtonSize, string> = {
  sm: "min-h-9 gap-1.5 rounded-lg px-3 text-sm",
  md: "min-h-12 gap-2 rounded-xl px-5 text-base",
  lg: "min-h-14 gap-2.5 rounded-2xl px-6 text-lg",
};

export interface ButtonProps extends Omit<HTMLMotionProps<"button">, "children"> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: IconName;
  iconRight?: IconName;
  children?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", icon, iconRight, className, children, type = "button", disabled, ...rest },
  ref,
) {
  return (
    <motion.button
      ref={ref}
      type={type}
      disabled={disabled}
      whileHover={disabled ? undefined : { y: -1 }}
      whileTap={disabled ? undefined : { scale: 0.97 }}
      transition={spring}
      className={cx(
        "inline-flex select-none items-center justify-center font-semibold transition-[background-color,filter,box-shadow] duration-200 disabled:opacity-45",
        VARIANT[variant],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {icon && <Icon name={icon} size={size === "sm" ? 16 : 20} />}
      {children}
      {iconRight && <Icon name={iconRight} size={size === "sm" ? 16 : 20} />}
    </motion.button>
  );
});

/** A square icon-only button. The label is required, for screen readers and the tooltip. */
export function IconButton({ icon, label, className, ...rest }: Omit<ButtonProps, "icon" | "children"> & { icon: IconName; label: string }) {
  return (
    <Button aria-label={label} title={label} className={cx("!px-0 aspect-square", className)} icon={icon} {...rest} />
  );
}
