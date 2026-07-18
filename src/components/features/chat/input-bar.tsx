"use client";

import { useState, useRef, useCallback, useMemo } from "react";
import { Send, Paperclip, ChevronDown, X, FileText, FileDiff, Sparkles, Square, Eye, Terminal, Globe2 } from "@/components/ui/pixel-icon";
import { PromptOptimizer } from "./prompt-optimizer-lite";
import { CommandMenu } from "./command-menu";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { AGENT_ROLES } from "@/lib/theme";
import {
  handleComposerSubmit,
  shouldShowMenu,
  filterCommands,
  IDE_MODE_AVAILABLE,
} from "@/lib/commands";
import type { CommandContext, SlashCommand } from "@/lib/commands";
import { cn } from "@/lib/utils";
import type { Attachment, CodeAssistantMode, ExternalProvider } from "@/lib/types";

interface InputBarProps {
  onSend: (message: string, role: string, attachments?: Attachment[]) => void;
  onRoleChange?: (role: string) => void;
  activeRole?: string;
  isLoading: boolean;
  isMax?: boolean;
  onMaxChange?: (val: boolean) => void;
  onNewChat?: () => void;
  onToggleLowResource?: () => void;
  onNavigate?: (path: string) => void;
  isWebSearchEnabled?: boolean;
  onWebSearchChange?: (val: boolean) => void;
  externalProvider?: ExternalProvider;
  onExternalProviderChange?: (provider: ExternalProvider) => void;
  isOpenClawOnboarding?: boolean;
  onOpenClawCodexOnboard?: () => void;
  assistantMode?: CodeAssistantMode;
  onAssistantModeChange?: (mode: CodeAssistantMode) => void;
  onStopAgent?: () => void;
  onSetReadOnly?: () => void;
  onDisableShellForRun?: () => void;
  steering?: {
    readOnly: boolean;
    noShell: boolean;
  };
  /** WP-38: hides the role dropdown for surfaces (like /ide) that lock the role externally. */
  hideRoleSelector?: boolean;
  /** WP-38: IDE mode's "attach active file" button. Resolves to null if there is nothing to attach. */
  onRequestActiveFileAttachment?: () => Attachment | null | Promise<Attachment | null>;
}

const ASSISTANT_MODES: Array<{ id: CodeAssistantMode; label: string }> = [
  { id: "manual", label: "Manual" },
  { id: "auto", label: "Auto" },
  { id: "review", label: "Review" },
];

const EXTERNAL_PROVIDERS: Array<{ id: ExternalProvider; label: string; hint: string }> = [
  { id: "auto", label: "Auto", hint: "Automatic provider order (recommended)" },
  { id: "codex", label: "Codex", hint: "Force Codex CLI when MAX is active" },
  { id: "openrouter", label: "OpenRouter", hint: "Force OpenRouter when MAX is active" },
  { id: "gemini", label: "Gemini", hint: "Force Gemini when MAX is active" },
];

export function InputBar({
  onSend,
  onRoleChange,
  activeRole,
  isLoading,
  isMax = false,
  onMaxChange,
  onNewChat,
  onToggleLowResource,
  onNavigate,
  isWebSearchEnabled = false,
  onWebSearchChange,
  externalProvider = "auto",
  onExternalProviderChange,
  isOpenClawOnboarding = false,
  onOpenClawCodexOnboard,
  assistantMode = "manual",
  onAssistantModeChange,
  onStopAgent,
  onSetReadOnly,
  onDisableShellForRun,
  steering,
  hideRoleSelector = false,
  onRequestActiveFileAttachment,
}: InputBarProps) {
  // WP-40: the active role is owned by the chat context, not local state.
  const selectedRole = AGENT_ROLES.find((r) => r.id === activeRole) ?? AGENT_ROLES[0];
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [input, setInput] = useState("");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [showOptimizer, setShowOptimizer] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const [menuDismissed, setMenuDismissed] = useState(false);
  const [menuIndex, setMenuIndex] = useState(0);

  const menuItems = useMemo<SlashCommand[]>(
    () => (shouldShowMenu(input) && !menuDismissed ? filterCommands(input) : []),
    [input, menuDismissed]
  );
  const menuOpen = menuItems.length > 0;
  const activeMenuIndex = Math.min(menuIndex, Math.max(0, menuItems.length - 1));

  const handleRoleSelect = useCallback(
    (role: (typeof AGENT_ROLES)[number]) => {
      onRoleChange?.(role.id);
    },
    [onRoleChange]
  );

  const clearComposer = useCallback(() => {
    setInput("");
    setAttachments([]);
    setHint(null);
    setMenuDismissed(false);
    setMenuIndex(0);
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  }, []);

  const commandContext = useMemo<CommandContext>(
    () => ({
      setActiveRole: (role) => onRoleChange?.(role),
      newChat: () => onNewChat?.(),
      toggleMax: () => onMaxChange?.(!isMax),
      toggleWebSearch: () => onWebSearchChange?.(!isWebSearchEnabled),
      toggleLowResource: () => onToggleLowResource?.(),
      navigate: (path) => onNavigate?.(path),
      sendMessage: (text, role) => onSend(text, role),
      focusInput: () => textareaRef.current?.focus(),
      notify: (message) => setHint(message),
      ideAvailable: IDE_MODE_AVAILABLE,
    }),
    [onRoleChange, onNewChat, onMaxChange, isMax, onWebSearchChange, isWebSearchEnabled, onToggleLowResource, onNavigate, onSend]
  );

  // Run a raw composer string: dispatch a slash command or send plain text.
  const runComposer = useCallback(
    (raw: string) => {
      const trimmed = raw.trim();
      if (!trimmed || isLoading) return;
      const outcome = handleComposerSubmit(trimmed, commandContext);
      if (outcome.type === "unknown") {
        setHint(`comando desconhecido: /${outcome.name} — /help para ver os comandos`);
        return;
      }
      if (outcome.type === "command") {
        if (outcome.result.openMenu) {
          setInput("/");
          setMenuDismissed(false);
          setMenuIndex(0);
          textareaRef.current?.focus();
          return;
        }
        clearComposer();
        return;
      }
      onSend(outcome.text, selectedRole.id, attachments.length > 0 ? attachments : undefined);
      clearComposer();
    },
    [isLoading, commandContext, onSend, selectedRole, attachments, clearComposer]
  );

  const handleSubmit = useCallback(() => {
    runComposer(input);
  }, [runComposer, input]);

  const completeCommand = useCallback((command: SlashCommand) => {
    setInput(`/${command.name} `);
    setMenuDismissed(true);
    setMenuIndex(0);
    textareaRef.current?.focus();
  }, []);

  const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files) return;
    const newAttachments: Attachment[] = Array.from(files).map((file) => ({
      name: file.name,
      type: file.type.startsWith("image/") ? "image" as const : "file" as const,
      url: URL.createObjectURL(file),
    }));
    setAttachments((prev) => [...prev, ...newAttachments]);
    e.target.value = "";
  }, []);

  const removeAttachment = useCallback((index: number) => {
    setAttachments((prev) => {
      const removed = prev[index];
      if (removed?.url.startsWith("blob:")) URL.revokeObjectURL(removed.url);
      return prev.filter((_, i) => i !== index);
    });
  }, []);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    // When the command menu is open, the arrow/Enter/Tab/Esc keys belong to it —
    // Enter must NOT send the message (WP-40 risk (b): binary rule).
    if (menuOpen) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setMenuIndex((i) => (i + 1) % menuItems.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setMenuIndex((i) => (i - 1 + menuItems.length) % menuItems.length);
        return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        runComposer(`/${menuItems[activeMenuIndex].name}`);
        return;
      }
      if (e.key === "Tab") {
        e.preventDefault();
        completeCommand(menuItems[activeMenuIndex]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setMenuDismissed(true);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    setMenuDismissed(false);
    setMenuIndex(0);
    if (hint) setHint(null);
    const el = e.target;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 200) + "px";
  };

  return (
    <div className="border-t border-border/70 bg-card px-3 py-3 sm:px-4">
      <div className="mx-auto max-w-6xl space-y-2">
        <div className="flex items-end gap-2">
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept="image/*,.txt,.md,.csv,.json,.pdf"
            onChange={handleFileSelect}
            className="hidden"
          />
          <Button
            aria-label="Attach file"
            variant="ghost"
            size="icon"
            className="mb-1 shrink-0 text-muted-foreground"
            onClick={() => fileInputRef.current?.click()}
          >
            <Paperclip className="h-4 w-4" />
          </Button>

          {onRequestActiveFileAttachment && (
            <Button
              aria-label="Attach active file"
              variant="ghost"
              size="icon"
              className="mb-1 shrink-0 text-muted-foreground"
              title="Anexar arquivo ativo do editor"
              onClick={async () => {
                const attachment = await onRequestActiveFileAttachment();
                if (attachment) setAttachments((prev) => [...prev, attachment]);
              }}
            >
              <FileDiff className="h-4 w-4" />
            </Button>
          )}

          <div className="relative flex-1">
            {menuOpen && (
              <CommandMenu
                commands={menuItems}
                activeIndex={activeMenuIndex}
                onSelect={(command) => runComposer(`/${command.name}`)}
                onHover={setMenuIndex}
              />
            )}
            <Textarea
              ref={textareaRef}
              value={input}
              onChange={handleInput}
              onKeyDown={handleKeyDown}
              placeholder="Ask dora anything...  (digite / para comandos)"
              className="min-h-[44px] max-h-[200px] resize-none border-border/80 bg-background/80 pr-12"
              rows={1}
              aria-expanded={menuOpen}
            />
          </div>

          <Button
            aria-label="Send message"
            onClick={handleSubmit}
            disabled={!input.trim() || isLoading}
            size="icon"
            className="mb-1 shrink-0 bg-primary hover:bg-primary/90"
          >
            <Send className="h-4 w-4" />
          </Button>

          <Button
            aria-label="Optimize prompt"
            variant="ghost"
            size="icon"
            className="mb-1 shrink-0 text-muted-foreground hover:text-role-pm"
            onClick={() => setShowOptimizer(true)}
            disabled={!input.trim() || isLoading}
            title="Otimizar prompt com IA"
          >
            <Sparkles className="h-4 w-4" />
          </Button>
        </div>

        {hint && (
          <div className="flex items-center gap-2 border-2 border-role-pm/50 bg-role-pm/10 px-2.5 py-1 text-xs text-foreground">
            <span className="flex-1">{hint}</span>
            <button
              type="button"
              onClick={() => setHint(null)}
              className="shrink-0 text-muted-foreground hover:text-foreground"
              aria-label="Dispensar aviso"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        )}

        {attachments.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {attachments.map((att, idx) => (
              <div
                key={`${att.name}-${idx}`}
                className="flex items-center gap-1.5 rounded-none border border-border bg-muted/60 px-2 py-1 text-xs"
              >
                {att.type === "image" ? (
                  <img src={att.url} alt={att.name} className="h-6 w-6 rounded-none object-cover" />
                ) : (
                  <FileText className="h-3.5 w-3.5 text-muted-foreground" />
                )}
                <span className="max-w-[120px] truncate text-muted-foreground">{att.name}</span>
                <button
                  type="button"
                  onClick={() => removeAttachment(idx)}
                  className="ml-0.5 rounded-none p-0.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 sm:gap-2.5">
          {isLoading && (
            <div className="inline-flex items-center overflow-hidden rounded-none border border-input bg-background">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-8 w-8 rounded-none text-muted-foreground hover:text-destructive"
                onClick={onStopAgent}
                title="Stop"
              >
                <Square className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className={cn(
                  "h-8 w-8 rounded-none text-muted-foreground",
                  steering?.readOnly && "bg-accent/20 text-foreground"
                )}
                onClick={onSetReadOnly}
                title="Read only"
              >
                <Eye className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className={cn(
                  "h-8 w-8 rounded-none text-muted-foreground",
                  steering?.noShell && "bg-accent/20 text-foreground"
                )}
                onClick={onDisableShellForRun}
                title="No shell"
              >
                <Terminal className="h-3.5 w-3.5" />
              </Button>
            </div>
          )}

          {!hideRoleSelector && (
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex h-8 items-center justify-center gap-1 rounded-none border border-input bg-background px-2.5 text-xs font-medium transition-none hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ring-offset-background">
                {selectedRole.label.split(" ")[0]}
                <ChevronDown className="h-3 w-3" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                {AGENT_ROLES.map((role) => (
                  <DropdownMenuItem
                    key={role.id}
                    onClick={() => handleRoleSelect(role)}
                    className={cn(selectedRole.id === role.id && "bg-accent/10")}
                  >
                    {role.label}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          )}

          <div className="inline-flex">
            <button
              type="button"
              aria-label="Toggle MAX mode"
              onClick={() => onMaxChange?.(!isMax)}
              className={cn(
                "h-8 rounded-none border border-r-0 px-2.5 text-xs font-semibold transition-none",
                isMax
                  ? "border-role-pm/60 bg-role-pm/15 text-role-pm"
                  : "border-input bg-background text-muted-foreground hover:border-role-pm/40 hover:text-foreground"
              )}
              title={
                isMax
                  ? "MAX: cloud model active (click to disable)"
                  : "Enable MAX mode to route to cloud model"
              }
            >
              MAX
            </button>

            <DropdownMenu>
              <DropdownMenuTrigger
                aria-label="Select external provider"
                className={cn(
                  "inline-flex h-8 items-center justify-center rounded-none border px-2 transition-none",
                  isMax
                    ? "border-role-pm/60 bg-role-pm/15 text-role-pm hover:bg-role-pm/25"
                    : "border-input bg-background text-muted-foreground hover:border-role-pm/40 hover:text-foreground"
                )}
                title={`External provider: ${EXTERNAL_PROVIDERS.find((p) => p.id === externalProvider)?.label ?? "Auto"}`}
              >
                <ChevronDown className="h-3 w-3" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                {EXTERNAL_PROVIDERS.map((provider) => (
                  <DropdownMenuItem
                    key={provider.id}
                    onClick={() => onExternalProviderChange?.(provider.id)}
                    className={cn(externalProvider === provider.id && "bg-accent/10")}
                    title={provider.hint}
                  >
                    {provider.label}
                  </DropdownMenuItem>
                ))}
                {onOpenClawCodexOnboard && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      onClick={onOpenClawCodexOnboard}
                      disabled={isOpenClawOnboarding}
                      title="Run openclaw onboard --auth-choice openai-codex"
                    >
                      <Terminal className="h-3.5 w-3.5" />
                      {isOpenClawOnboarding ? "Codex Auth..." : "Codex Auth"}
                    </DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>

          <label
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-none border px-2.5 text-xs font-medium transition-none",
              isWebSearchEnabled
                ? "border-role-scientist/60 bg-role-scientist/15 text-role-scientist"
                : "border-input bg-background text-muted-foreground hover:border-role-scientist/40 hover:text-foreground"
            )}
            title={
              isWebSearchEnabled
                ? "Web search enabled through SearXNG"
                : "Web search disabled"
            }
          >
            <Globe2 className="h-3.5 w-3.5" />
            <span>Web</span>
            <Switch
              size="sm"
              checked={isWebSearchEnabled}
              onCheckedChange={(checked) => onWebSearchChange?.(checked)}
              aria-label="Toggle web search"
            />
          </label>

          <DropdownMenu>
            <DropdownMenuTrigger className="inline-flex h-8 items-center justify-center gap-1 rounded-none border border-input bg-background px-2.5 text-xs font-medium transition-none hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 ring-offset-background">
              {ASSISTANT_MODES.find((m) => m.id === assistantMode)?.label ?? "Manual"}
              <ChevronDown className="h-3 w-3" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {ASSISTANT_MODES.map((mode) => (
                <DropdownMenuItem
                  key={mode.id}
                  onClick={() => onAssistantModeChange?.(mode.id)}
                  className={cn(assistantMode === mode.id && "bg-accent/10")}
                >
                  {mode.label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {showOptimizer && (
        <PromptOptimizer
          draftPrompt={input}
          activeRole={selectedRole.id}
          onAccept={(optimized) => {
            setInput(optimized);
            setShowOptimizer(false);
          }}
          onCancel={() => setShowOptimizer(false)}
        />
      )}
    </div>
  );
}
