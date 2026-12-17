import { cn } from "@/lib/utils";

export function initials(fullName: string): string {
  const parts = fullName.trim().split(/\s+/).filter(Boolean);
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

const sizes = {
  xs: "size-6 text-[10px]",
  sm: "size-7 text-[10px]",
  md: "size-8 text-[11px]",
  lg: "size-10 text-xs",
} as const;

export function UserAvatar({
  name,
  size = "md",
  className,
}: {
  name: string;
  size?: keyof typeof sizes;
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-navy to-slate-700 font-semibold tracking-wide text-white ring-2 ring-white/70",
        sizes[size],
        className,
      )}
    >
      {initials(name) || "?"}
    </span>
  );
}
