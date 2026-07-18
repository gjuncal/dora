"use client";

import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useToolStatus } from "@/lib/hooks/use-tool-status";
import { testProvider, type CloudProviderName, type ProviderTestResult } from "@/lib/cli/providers";
import {
  Cpu,
  Cloud,
  ShieldCheck,
  Globe,
  Mail,
  KanbanSquare,
  Info,
  Loader2,
  TestTube2,
} from "@/components/ui/pixel-icon";
import { cn } from "@/lib/utils";

interface IntegrationInfo {
  name: string;
  icon: React.ReactNode;
  description: string;
  detail: string;
  toolName?: string; // matches useToolStatus name for live status
  preConfigured?: boolean;
  providerName?: CloudProviderName;
}

const INTEGRATIONS: IntegrationInfo[] = [
  {
    name: "Ollama",
    icon: <Cpu className="h-4 w-4" />,
    description: "IA Local",
    detail:
      "Roda modelos de IA no seu computador sem internet. E o motor principal da dora para chat e fine-tuning.",
    toolName: "picoclaw",
  },
  {
    name: "OpenRouter",
    icon: <Cloud className="h-4 w-4" />,
    description: "Cloud LLM (modo MAX)",
    detail:
      "Provedor cloud ativado no modo MAX para acessar modelos maiores quando o modelo local nao e suficiente para a tarefa.",
    preConfigured: true,
    providerName: "openrouter",
  },
  {
    name: "Gemini",
    icon: <ShieldCheck className="h-4 w-4" />,
    description: "Fallback automatico",
    detail:
      "Servico de IA da Google usado como fallback automatico quando o OpenRouter esta indisponivel no modo MAX.",
    preConfigured: true,
    providerName: "gemini",
  },
  {
    name: "gogcli",
    icon: <Globe className="h-4 w-4" />,
    description: "Google Workspace",
    detail:
      "Conecta ao Google Drive, Docs, Calendar e Gmail para ler e gerenciar documentos e agenda diretamente da dora.",
    toolName: "gogcli",
    preConfigured: true,
  },
  {
    name: "himalaya",
    icon: <Mail className="h-4 w-4" />,
    description: "Email CLI",
    detail:
      "Cliente de email que permite ler e enviar emails diretamente pela interface da dora sem sair da aplicacao.",
    toolName: "himalaya",
  },
  {
    name: "Vikunja (vja)",
    icon: <KanbanSquare className="h-4 w-4" />,
    description: "Gerenciamento de Tarefas",
    detail:
      "Integracao com Vikunja para visualizar, criar e gerenciar tarefas no quadro Kanban da dora.",
    toolName: "vja",
  },
];

export function ApiIntegrationsCard() {
  const { tools } = useToolStatus();
  const [providerTests, setProviderTests] = useState<Record<CloudProviderName, ProviderTestResult | null>>({
    openrouter: null,
    gemini: null,
  });
  const [testingProvider, setTestingProvider] = useState<CloudProviderName | null>(null);

  function getStatus(integration: IntegrationInfo): {
    label: string;
    variant: "secondary" | "outline" | "destructive";
    dotClass: string;
  } {
    if (integration.toolName) {
      const tool = tools.find((t) => t.name === integration.toolName);
      if (tool?.status === "online") {
        return {
          label: "Online",
          variant: "secondary",
          dotClass: "bg-[hsl(var(--status-online))]",
        };
      }
      return {
        label: "Offline",
        variant: "outline",
        dotClass: "bg-[hsl(var(--status-offline))]",
      };
    }
    if (integration.preConfigured) {
      return {
        label: "Pre-configurado",
        variant: "secondary",
        dotClass: "bg-[hsl(var(--status-online))]",
      };
    }
    return {
      label: "N/A",
      variant: "outline",
      dotClass: "bg-muted-foreground",
    };
  }

  async function handleProviderTest(provider: CloudProviderName) {
    setTestingProvider(provider);
    try {
      const result = await testProvider(provider);
      setProviderTests((prev) => ({ ...prev, [provider]: result }));
    } finally {
      setTestingProvider((current) => (current === provider ? null : current));
    }
  }

  function providerTestText(result: ProviderTestResult | null | undefined): string | null {
    if (!result) return null;
    if (result.success) {
      const latency = typeof result.latency_ms === "number" ? ` · ${result.latency_ms} ms` : "";
      return `Auth ok${latency}`;
    }
    if (!result.configured) return "Chave ausente";
    return result.failure_reason || result.failure_code || "Falha no teste";
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">API &amp; Integracoes</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Beta notice */}
        <div className="flex items-start gap-2.5 rounded-none border border-primary/30 bg-primary/5 px-3 py-2.5">
          <Info className="h-4 w-4 text-primary shrink-0 mt-0.5" />
          <div className="text-xs text-muted-foreground">
            <p className="font-medium text-foreground">Versao Beta</p>
            <p className="mt-0.5">
              Chaves de API para OpenRouter e Gemini ja estao pre-configuradas.
              Voce nao precisa configurar nada para testar — apenas use a aplicacao normalmente.
            </p>
          </div>
        </div>

        {/* Integration grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {INTEGRATIONS.map((integration) => {
            const status = getStatus(integration);
            return (
              <div
                key={integration.name}
                className="rounded-none border border-border p-3 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className="w-7 h-7 rounded-none bg-muted flex items-center justify-center text-muted-foreground">
                      {integration.icon}
                    </div>
                    <div>
                      <p className="text-sm font-medium">{integration.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {integration.description}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span
                      className={cn("w-1.5 h-1.5 rounded-none", status.dotClass)}
                    />
                    <Badge variant={status.variant} className="text-xs">
                      {status.label}
                    </Badge>
                  </div>
                </div>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  {integration.detail}
                </p>
                {integration.providerName && (
                  <div className="flex items-center justify-between gap-2 pt-1">
                    <p
                      className={cn(
                        "min-w-0 truncate text-xs",
                        providerTests[integration.providerName]?.success
                          ? "text-[hsl(var(--status-online))]"
                          : providerTests[integration.providerName]
                            ? "text-destructive"
                            : "text-muted-foreground"
                      )}
                    >
                      {providerTestText(providerTests[integration.providerName]) ?? "Teste de autenticacao disponivel"}
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-7 shrink-0 gap-1 px-2 text-xs"
                      onClick={() => handleProviderTest(integration.providerName!)}
                      disabled={testingProvider === integration.providerName}
                    >
                      {testingProvider === integration.providerName ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <TestTube2 className="h-3 w-3" />
                      )}
                      Testar
                    </Button>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Future note */}
        <p className="text-xs text-muted-foreground">
          Em versoes futuras, esta secao permitira inserir e gerenciar suas proprias chaves de API diretamente pela interface.
        </p>
      </CardContent>
    </Card>
  );
}
