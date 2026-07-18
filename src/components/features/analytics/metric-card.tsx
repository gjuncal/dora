import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { TrendingUp, TrendingDown, Minus } from "@/components/ui/pixel-icon";
import type { IconComponent } from "@/components/ui/pixel-icon";

interface MetricCardProps {
  title: string;
  value: string | number;
  change?: number;           // percentage change
  subtitle?: string;
  icon?: IconComponent;
}

export function MetricCard({ title, value, change, subtitle, icon: Icon }: MetricCardProps) {
  const trend = change === undefined ? "neutral" : change > 0 ? "up" : change < 0 ? "down" : "neutral";

  return (
    <Card>
      <CardContent className="flex min-h-32 items-center justify-between gap-4 p-6">
        <div>
          <p className="text-xl font-semibold lowercase leading-none text-primary">{title}</p>
          <div className="mt-5 flex items-end gap-3">
            <span className="text-5xl font-bold leading-none text-foreground">{value}</span>
            {change !== undefined && (
              <span className={cn(
                 "mb-1 flex items-center gap-1 text-lg font-semibold",
                 trend === "up" && "text-[hsl(var(--status-online))]",
                 trend === "down" && "text-destructive",
              )}>
                {trend === "up" && <TrendingUp className="h-5 w-5" />}
                {trend === "down" && <TrendingDown className="h-5 w-5" />}
                {trend === "neutral" && <Minus className="h-5 w-5" />}
                {Math.abs(change).toFixed(1)}%
              </span>
            )}
          </div>
          {subtitle && <p className="mt-3 text-xl lowercase leading-none text-primary">{subtitle}</p>}
        </div>
        {Icon && <Icon className="h-14 w-14 shrink-0 text-primary opacity-90" />}
      </CardContent>
    </Card>
  );
}
