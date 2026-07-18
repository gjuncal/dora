"use client";

import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { Message } from "@/lib/types";
import { Clock, FlaskConical, Code2, ClipboardList, MessageCircle, User, FileText } from "@/components/ui/pixel-icon";

const ROLE_CONFIG = {
  matue: { icon: MessageCircle, label: "Matue", color: "text-role-matue" },
  "material-scientist": { icon: FlaskConical, label: "Scientist", color: "text-role-scientist" },
  developer: { icon: Code2, label: "Developer", color: "text-role-developer" },
  "project-manager": { icon: ClipboardList, label: "PM", color: "text-role-pm" },
};

interface MessageBubbleProps {
  message: Message;
  onApproveTool?: (approvalId: string) => void;
  onDenyTool?: (approvalId: string) => void;
  onApproveEscalation?: () => void;
  onDenyEscalation?: () => void;
}

export function MessageBubble({ message, onApproveTool, onDenyTool, onApproveEscalation, onDenyEscalation }: MessageBubbleProps) {
  const isUser = message.role === "user";
  const roleConfig = message.agentRole ? ROLE_CONFIG[message.agentRole] : null;
  const assistantMeta = [
    message.agentModel,
    message.modelProfile,
    typeof message.estimatedCostUsd === "number" ? `$${message.estimatedCostUsd.toFixed(4)}` : undefined,
  ].filter(Boolean);

  if (message.role === "system" && message.toolApproval) {
    const status = message.toolApproval.status;
    const isPending = status === "pending";
    return (
      <div className="flex justify-start mb-2">
        <div className="w-full max-w-[85%] rounded-none border border-border bg-muted/50 p-3 text-xs">
          <div className="flex items-center justify-between gap-3">
            <div className="font-semibold">
              {status === "pending" && "Approval Required"}
              {status === "approved" && "Approved"}
              {status === "denied" && "Denied"}
              {status === "blocked" && "Blocked"}
            </div>
            <Badge variant="outline" className="h-5 text-xs px-2">
              {message.toolApproval.action}
            </Badge>
          </div>

          {message.toolApproval.reason && (
            <p className="mt-2 text-muted-foreground">{message.toolApproval.reason}</p>
          )}

          <pre className="mt-2 rounded-none border border-border bg-background/60 p-2 overflow-x-auto whitespace-pre-wrap break-words text-xs">
            {JSON.stringify(message.toolApproval.params, null, 2)}
          </pre>

          {isPending && onApproveTool && onDenyTool && (
            <div className="mt-3 flex items-center gap-2">
              <Button
                type="button"
                variant="default"
                size="xs"
                onClick={() => onApproveTool(message.toolApproval!.id)}
              >
                Approve
              </Button>
              <Button
                type="button"
                variant="destructive"
                size="xs"
                onClick={() => onDenyTool(message.toolApproval!.id)}
              >
                Deny
              </Button>
            </div>
          )}
        </div>
      </div>
    );
  }

  // Tool result messages rendered as a collapsible panel
  if (message.role === "system" && message.content.startsWith("[Tool:")) {
    const lines = message.content.split("\n");
    const header = lines[0];
    const body = lines.slice(1).join("\n").trim();
    const artifactCount = message.artifacts?.length ?? 0;

    let filePath = "";
    try {
      if (body) {
        const parsed = JSON.parse(body);
        if (parsed && typeof parsed === "object" && parsed.path && typeof parsed.path === "string") {
          filePath = parsed.path;
        }
      }
    } catch {
      // Not JSON or unable to parse
    }

    return (
      <div className="flex justify-start mb-2">
        <details className="w-full max-w-[92%] overflow-hidden rounded-none border border-border bg-muted/50 text-xs font-mono">
          <summary className="flex cursor-pointer items-center justify-between px-3 py-1.5 text-muted-foreground hover:text-foreground select-none">
            <div className="flex items-center gap-2">
              <span className="text-role-pm">Tool</span>
              <span className="truncate">{header}</span>
            </div>
            <div className="flex items-center gap-2">
              {artifactCount > 0 && (
                <span className="rounded-none bg-accent/20 px-1.5 py-0.5 text-xs text-accent-foreground">
                  {artifactCount} artifacts
                </span>
              )}
              {filePath && (
              <button
                type="button"
                onClick={async (e) => {
                  e.preventDefault();
                  const { open } = await import("@tauri-apps/plugin-shell");
                  try {
                    await open(filePath);
                  } catch (err) {
                    console.error("Failed to open file:", err);
                  }
                }}
                className="px-2 py-0.5 ml-2 shrink-0 rounded-none bg-accent/20 hover:bg-accent text-accent-foreground flex items-center gap-1 border border-accent/30 text-xs"
              >
                <span>Open</span>
              </button>
              )}
            </div>
          </summary>
          {body && (
            <pre className="px-3 py-2 overflow-x-auto text-foreground/80 border-t border-border whitespace-pre-wrap break-words">
              {body}
            </pre>
          )}
        </details>
      </div>
    );
  }

  // Cloud-escalation timeout messages
  if (message.role === "system" && message.content.startsWith("[Timeout]")) {
    const isPending = message.content.includes("Deseja escalar");
    return (
      <div className="flex justify-start mb-2">
        <div className={cn(
          "w-full max-w-[85%] rounded-none border p-3 text-xs",
          isPending ? "border-role-pm/40 bg-role-pm/5" : "border-border bg-muted/50"
        )}>
          <div className="mb-2 flex items-center gap-2">
            <Clock className="h-3.5 w-3.5 text-role-pm" />
            <span className="font-semibold text-role-pm">Timeout</span>
          </div>
          <p className="text-muted-foreground">{message.content.replace(/^\[Timeout\]\s*/, "")}</p>
          {isPending && onApproveEscalation && onDenyEscalation && (
            <div className="mt-3 flex items-center gap-2">
              <Button type="button" variant="default" size="xs" onClick={onApproveEscalation}>
                Escalar para nuvem
              </Button>
              <Button type="button" variant="outline" size="xs" onClick={onDenyEscalation}>
                Cancelar
              </Button>
            </div>
          )}
        </div>
      </div>
    );
  }

  if (message.role === "system") return null;

  return (
    <div className={cn("flex gap-3 animate-fade-up", isUser && "flex-row-reverse")}>
      <Avatar className="w-8 h-8 shrink-0 mt-1">
        <AvatarFallback
          className={cn(
            "text-xs",
            isUser ? "bg-secondary text-secondary-foreground" : "bg-primary/10 text-primary"
          )}
        >
          {isUser ? <User className="w-4 h-4" /> : "TC"}
        </AvatarFallback>
      </Avatar>

      <div className={cn("max-w-[88%] space-y-1 sm:max-w-[78%]", isUser && "items-end")}>
        {!isUser && roleConfig && (
          <div className="flex items-center gap-1.5 mb-1">
            <roleConfig.icon className={cn("w-3 h-3", roleConfig.color)} />
            <span className={cn("text-xs font-medium", roleConfig.color)}>{roleConfig.label}</span>
            {message.agentLayer && (
              <Badge variant="outline" className="text-xs h-4 px-1">
                {message.agentLayer}
              </Badge>
            )}
            {assistantMeta.length > 0 && (
              <span className="min-w-0 truncate text-xs text-muted-foreground">
                {assistantMeta.join(" · ")}
              </span>
            )}
          </div>
        )}

        <div
          className={cn(
            "rounded-none px-4 py-3 text-sm leading-relaxed",
            isUser
              ? "bg-primary text-primary-foreground shadow-[3px_3px_0_hsl(var(--accent)/0.45)]"
              : "bg-card border border-border shadow-[3px_3px_0_hsl(var(--primary)/0.22)]"
          )}
        >
          {isUser ? (
            <>
              <p className="whitespace-pre-wrap">{message.content}</p>
              {message.attachments && message.attachments.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {message.attachments.map((att, idx) => (
                    att.type === "image" ? (
                      <img
                        key={idx}
                        src={att.url}
                        alt={att.name}
                        className="h-12 w-12 rounded-none object-cover border border-primary-foreground/20"
                      />
                    ) : (
                      <div key={idx} className="flex items-center gap-1 rounded-none bg-primary-foreground/10 px-2 py-1 text-xs">
                        <FileText className="h-3 w-3" />
                        <span className="max-w-[100px] truncate">{att.name}</span>
                      </div>
                    )
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="prose prose-sm dark:prose-invert max-w-none prose-p:my-1 prose-pre:my-2 prose-code:text-primary">
              <ReactMarkdown
                rehypePlugins={[rehypeHighlight]}
                remarkPlugins={[remarkGfm]}
                components={{
                  code({ className, children, ...props }: any) {
                    const isBlock = className?.startsWith("language-");
                    const language = className?.replace("language-", "") ?? "";
                    const codeText = String(children).replace(/\n$/, "");

                    if (!isBlock) {
                      return (
                        <code className={className} {...props}>
                          {children}
                        </code>
                      );
                    }

                    const ext: Record<string, string> = {
                      python: "py",
                      typescript: "ts",
                      javascript: "js",
                      json: "json",
                      bash: "sh",
                      shell: "sh",
                      rust: "rs",
                      yaml: "yaml",
                      toml: "toml",
                      css: "css",
                      html: "html",
                    };
                    const filename = `output.${ext[language] ?? language ?? "txt"}`;

                    const handleSave = async () => {
                      const { execFileWrite } = await import("@/lib/cli/executor");
                      const downloads = "~/Downloads/" + filename;
                      await execFileWrite(downloads, codeText);
                    };

                    return (
                      <div className="relative group my-2">
                        <div className="absolute right-2 top-1.5 flex gap-1 opacity-0 group-hover:opacity-100 transition-none z-10">
                          <button
                            onClick={() => navigator.clipboard.writeText(codeText)}
                            className="px-2 py-0.5 text-xs rounded-none bg-muted hover:bg-accent text-muted-foreground hover:text-foreground transition-none"
                            title="Copy"
                          >
                            Copy
                          </button>
                          <button
                            onClick={handleSave}
                            className="px-2 py-0.5 text-xs rounded-none bg-muted hover:bg-accent text-muted-foreground hover:text-foreground transition-none"
                            title={`Save as ${filename}`}
                          >
                            Save
                          </button>
                        </div>
                        <code className={className} {...props}>
                          {children}
                        </code>
                      </div>
                    );
                  },
                }}
              >
                {message.content}
              </ReactMarkdown>
            </div>
          )}
        </div>

        <span className="text-xs text-muted-foreground px-1">
          {new Date(message.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
        </span>
      </div>
    </div>
  );
}
