"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  MessageSquare,
  Code2,
  ListTodo,
  Atom,
  BookOpen,
  KanbanSquare,
  Mail,
  BarChart3,
  Settings,
  Sparkles,
  ChevronLeft,
  ChevronRight,
} from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { NAV_ITEMS } from "@/lib/theme";

const ICONS: Record<string, any> = {
  LayoutDashboard,
  MessageSquare,
  Code2,
  ListTodo,
  Atom,
  BookOpen,
  KanbanSquare,
  Mail,
  BarChart3,
  Sparkles,
  Settings,
};

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const pathname = usePathname();

  return (
    <TooltipProvider>
      <aside
        className={cn(
          "relative hidden h-full flex-col border-r-2 border-border transition-none md:flex",
          collapsed ? "w-[74px]" : "w-[var(--sidebar-width)]"
        )}
        style={{ background: "hsl(var(--sidebar))" }}
      >
        <div data-tauri-drag-region className="flex h-14 items-center gap-3 border-b-2 border-border px-5">
          <div className="pixel-panel flex h-10 w-10 items-center justify-center border-2 border-primary bg-[hsl(var(--primary)/0.28)] shadow-[4px_4px_0_hsl(var(--primary)/0.28)]">
            <img
              src="/brand/toneclaw-logo.png"
              alt="dora"
              className="pixelated h-8 w-8 object-contain"
            />
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <p className="pixel-glow truncate text-xl font-bold leading-none text-foreground">dora</p>
              <p className="mt-0.5 text-xs font-semibold lowercase leading-none text-primary">local workspace</p>
            </div>
          )}
        </div>

        <nav className="flex-1 space-y-4 overflow-y-auto px-4 py-5">
          {NAV_ITEMS.map((item) => {
            const isActive = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
            const Icon = ICONS[item.icon];

            const link = (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "group flex h-11 items-center gap-5 rounded-none border-2 border-transparent px-5 text-base font-bold lowercase leading-none transition-none",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ring-offset-background",
                  isActive
                    ? "pixel-panel border-primary bg-primary/15 text-primary shadow-[4px_4px_0_hsl(var(--primary)/0.22)]"
                    : "text-muted-foreground hover:border-border hover:bg-primary/10 hover:text-primary"
                )}
              >
                {Icon && <Icon className={cn("h-6 w-6 shrink-0", isActive && "text-primary")} />}
                {!collapsed && <span>{item.label}</span>}
              </Link>
            );

            if (collapsed) {
              return (
                <Tooltip key={item.href}>
                  <TooltipTrigger render={link} />
                  <TooltipContent side="right" className="ml-2">
                    {item.label}
                  </TooltipContent>
                </Tooltip>
              );
            }

            return link;
          })}
        </nav>

        <div className="border-t-2 border-border p-3">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setCollapsed((prev) => !prev)}
            className="w-full justify-center text-muted-foreground hover:text-foreground"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </Button>
        </div>
      </aside>
    </TooltipProvider>
  );
}
