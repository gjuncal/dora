"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { Sun, Moon, RotateCcw, Download, Menu } from "@/components/ui/pixel-icon";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Separator } from "@/components/ui/separator";
import { useChatContext } from "@/lib/context/chat-context";
import { exportSession } from "@/lib/cli/export";
import { NAV_ITEMS } from "@/lib/theme";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export function Header() {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const chat = useChatContext();

  const segments = pathname.split("/").filter(Boolean);
  const breadcrumb =
    segments.length === 0
      ? "Dashboard"
      : segments.map((s) => s.charAt(0).toUpperCase() + s.slice(1)).join(" / ");

  const showNewChat = pathname === "/chat" && chat && chat.messages.length > 0;

  return (
    <header
      data-tauri-drag-region
      className="flex h-14 items-center justify-between border-b-2 border-border bg-background px-4 sm:px-7"
    >
      <div className="flex items-center gap-2">
        <DropdownMenu>
          <DropdownMenuTrigger
            className={cn(buttonVariants({ variant: "ghost", size: "icon" }), "md:hidden")}
            aria-label="Open navigation"
          >
            <Menu className="h-4 w-4" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-52">
            {NAV_ITEMS.map((item) => (
              <DropdownMenuItem key={item.href} render={<Link href={item.href} />}>
                {item.label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <div className="min-w-0">
          <p className="truncate text-lg font-bold lowercase leading-none text-foreground">{breadcrumb}</p>
        </div>
      </div>

      <div className="flex items-center gap-1.5 sm:gap-2">
        {showNewChat && (
          <Button
            variant="ghost"
            size="sm"
            className="hidden gap-2 text-muted-foreground sm:inline-flex"
            onClick={() => chat.newChat()}
          >
            <RotateCcw className="h-4 w-4" />
            <span className="text-sm lowercase">new chat</span>
          </Button>
        )}

        {pathname === "/chat" && chat?.currentSessionId && (
          <DropdownMenu>
            <DropdownMenuTrigger
              className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "gap-2 text-muted-foreground")}
            >
              <Download className="h-4 w-4" />
              <span className="hidden text-sm lowercase sm:inline">export</span>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {(["markdown", "json", "csv"] as const).map((fmt) => (
                <DropdownMenuItem
                  key={fmt}
                  onClick={async () => {
                    if (!chat.currentSessionId) return;
                    await exportSession(chat.currentSessionId, fmt);
                  }}
                >
                  Export as {fmt.charAt(0).toUpperCase() + fmt.slice(1)}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )}

        <Separator orientation="vertical" className="hidden h-6 sm:block" />

        <Button
          variant="ghost"
          size="icon"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          className="text-muted-foreground hover:text-foreground"
          aria-label="Toggle theme"
        >
          {theme === "dark" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
        </Button>
      </div>
    </header>
  );
}
