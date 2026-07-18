"use client";

import { useState } from "react";
import { useToolStatus } from "@/lib/hooks/use-tool-status";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { SkillsManager } from "@/components/features/settings/skills-manager";
import { ApiIntegrationsCard } from "@/components/features/settings/api-integrations";
import { clearHistory } from "@/lib/cli/history";
import { listSessions, deleteSession } from "@/lib/cli/sessions";
import { createBackup, type BackupManifest } from "@/lib/cli/backup";
import { cn } from "@/lib/utils";

export default function SettingsPage() {
  const { tools, loading } = useToolStatus();
  const [clearDialogOpen, setClearDialogOpen] = useState(false);
  const [clearStatus, setClearStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [backupStatus, setBackupStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [lastBackup, setLastBackup] = useState<BackupManifest | null>(null);
  const [backupError, setBackupError] = useState("");

  async function handleBackupCreate() {
    setBackupStatus("loading");
    setBackupError("");
    const result = await createBackup();
    if ("error" in result) {
      setBackupStatus("error");
      setBackupError(result.error);
      return;
    }
    setLastBackup(result);
    setBackupStatus("success");
  }

  async function handleClearAllConversations() {
    setClearStatus("loading");
    try {
      await clearHistory();
      const sessions = await listSessions();
      await Promise.all(sessions.map((s) => deleteSession(s.id)));
      if (typeof window !== "undefined") {
        localStorage.removeItem("toneclaw-chat-messages");
        localStorage.removeItem("toneclaw-tool-metrics");
      }
      setClearStatus("success");
      setClearDialogOpen(false);
    } catch {
      setClearStatus("error");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">Settings</h1>
        <p className="text-sm text-muted-foreground mt-1">Agent configuration & tool health</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Tool Status</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-3">
              {[...Array(5)].map((_, i) => <Skeleton key={i} className="h-8 w-full" />)}
            </div>
          ) : (
            <div className="space-y-2">
              {tools.map((tool) => (
                <div key={tool.name} className="flex items-center justify-between py-2 border-b border-border last:border-0">
                  <div className="flex items-center gap-3">
                    <span className={cn(
                      "w-2 h-2 rounded-none",
                      tool.status === "online" && "bg-[hsl(var(--status-online))]",
                      tool.status === "offline" && "bg-[hsl(var(--status-offline))]",
                      tool.status === "warning" && "bg-[hsl(var(--status-warning))]",
                    )} />
                    <span className="text-sm font-medium">{tool.name}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {tool.version && (
                      <span className="text-xs text-muted-foreground font-mono">{tool.version}</span>
                    )}
                    <Badge variant={tool.installed ? "secondary" : "outline"} className="text-xs">
                      {tool.installed ? "Installed" : "Not Found"}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <ApiIntegrationsCard />

      <SkillsManager />

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Dados e Historico</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            Apague permanentemente todas as conversas, sessoes e historico de chat de todos os agentes.
          </p>
          {clearStatus === "success" && (
            <Badge variant="secondary" className="text-xs">Historico apagado com sucesso</Badge>
          )}
          {clearStatus === "error" && (
            <Badge variant="destructive" className="text-xs">Erro ao apagar historico</Badge>
          )}
          <Dialog open={clearDialogOpen} onOpenChange={setClearDialogOpen}>
            <DialogTrigger
              render={
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => { setClearStatus("idle"); setClearDialogOpen(true); }}
                />
              }
            >
              Apagar Todas as Conversas
            </DialogTrigger>
            <DialogContent showCloseButton={false}>
              <DialogHeader>
                <DialogTitle>Apagar todas as conversas?</DialogTitle>
                <DialogDescription>
                  Esta acao e permanente e nao pode ser desfeita. Todo o historico de chat, sessoes e metricas serao apagados.
                </DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <Button variant="outline" size="sm" onClick={() => setClearDialogOpen(false)}>
                  Cancelar
                </Button>
                <Button
                  variant="destructive"
                  size="sm"
                  disabled={clearStatus === "loading"}
                  onClick={handleClearAllConversations}
                >
                  {clearStatus === "loading" ? "Apagando..." : "Confirmar"}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Backup</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            Copia historico, memoria, sessoes, rascunhos, telemetria e os bancos cientificos de{" "}
            <code className="font-mono text-xs">agent/</code> para uma pasta em Documents.
          </p>
          {backupStatus === "success" && lastBackup && (
            <Badge variant="secondary" className="text-xs">
              Backup criado: {lastBackup.file_count} arquivos ({lastBackup.backup_dir})
            </Badge>
          )}
          {backupStatus === "error" && (
            <Badge variant="destructive" className="text-xs">Erro no backup: {backupError}</Badge>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={backupStatus === "loading"}
            onClick={handleBackupCreate}
          >
            {backupStatus === "loading" ? "Fazendo backup..." : "Fazer Backup Agora"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Quick Setup</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm text-muted-foreground">
          <p>Install Ollama and pull a model:</p>
          <pre className="bg-muted rounded-none p-3 font-mono text-xs">
            {`# Install Ollama from https://ollama.com\n# Then pull a model:\nollama pull qwen2.5-coder:7b\n\n# Or for deeper reasoning:\nollama pull deepseek-r1:7b`}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
