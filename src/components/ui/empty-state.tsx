import { PixelIcon, type PixelIconName } from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";

interface EmptyStateProps {
  icon: PixelIconName;
  title: string;
  hint?: string;
  className?: string;
}

export function EmptyState({ icon, title, hint, className }: EmptyStateProps) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 py-8 text-center", className)}>
      <div className="pixel-panel flex h-12 w-12 items-center justify-center border-2 border-border shadow-pixel-sm text-muted-foreground">
        <PixelIcon name={icon} size={24} />
      </div>
      <p className="text-base font-bold lowercase text-foreground">{title}</p>
      {hint && <p className="max-w-xs text-sm text-muted-foreground">{hint}</p>}
    </div>
  );
}
