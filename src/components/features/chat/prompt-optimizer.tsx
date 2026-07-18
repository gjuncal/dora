"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "@/components/ui/pixel-icon";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { execToolStreamInteractive, type ExecStreamHandle } from "@/lib/cli/executor";
import { parseStreamBuffer } from "@/lib/hooks/use-chat";

const META_PROMPT = `You are a prompt engineer. Rewrite the following user prompt to be clearer, more specific, and optimized for a language model with limited context window. Preserve the original intent and language. Return ONLY the improved prompt — no explanations, no preamble, no formatting markers.

User prompt:
`;

interface Props {
  draftPrompt: string;
  activeRole: string;
  onAccept: (optimized: string) => void;
  onCancel: () => void;
}

export function PromptOptimizer({ draftPrompt, activeRole, onAccept, onCancel }: Props) {
  const [optimized, setOptimized] = useState("");
  const [isOptimizing, setIsOptimizing] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const handleRef = useRef<ExecStreamHandle | null>(null);
  const optimizedRef = useRef("");

  const startOptimization = useCallback(async () => {
    setIsOptimizing(true);
    setError(null);
    setOptimized("");
    optimizedRef.current = "";

    try {
      const handle = await execToolStreamInteractive(
        {
          bin: "picoclaw",
          args: [
            "chat",
            "--message",
            META_PROMPT + draftPrompt,
            "--role",
            activeRole,
            "--stream",
            "--no-history",
          ],
        },
        (data) => {
          const parsed = parseStreamBuffer(data + "\n");
          for (const chunk of parsed.chunks) {
            if (chunk.response) {
              optimizedRef.current += chunk.response;
              setOptimized(optimizedRef.current);
            }
          }
        },
        (errLine) => {
          console.error("Optimizer stderr:", errLine);
        },
      );
      handleRef.current = handle;

      const result = await handle.done;
      if (!result.success && !optimizedRef.current) {
        setError("Falha ao otimizar o prompt. Verifique se o Ollama esta rodando.");
      }
    } catch (err) {
      setError(String(err));
    } finally {
      setIsOptimizing(false);
      handleRef.current = null;
    }
  }, [draftPrompt, activeRole]);

  useEffect(() => {
    startOptimization();
    return () => {
      handleRef.current?.kill();
    };
  }, [startOptimization]);

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onCancel(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Otimizar Prompt</DialogTitle>
          <DialogDescription>
            Versao otimizada do seu prompt para melhor desempenho com IA local.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">Original</p>
            <div className="rounded-none border border-border bg-muted/40 p-2.5 text-xs text-muted-foreground max-h-20 overflow-y-auto">
              {draftPrompt}
            </div>
          </div>

          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground">
              Otimizado {isOptimizing && <Loader2 className="inline h-3 w-3 animate-spin ml-1" />}
            </p>
            <div className="rounded-none border border-primary/20 bg-primary/5 p-2.5 text-xs min-h-[60px] max-h-40 overflow-y-auto whitespace-pre-wrap">
              {optimized || (isOptimizing ? "Otimizando..." : "")}
            </div>
          </div>

          {error && (
            <p className="text-xs text-destructive">{error}</p>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" size="sm" onClick={onCancel}>
            Cancelar
          </Button>
          <Button
            size="sm"
            disabled={isOptimizing || !optimized.trim()}
            onClick={() => onAccept(optimized.trim())}
          >
            Aceitar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
