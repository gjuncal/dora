"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Download,
  CheckCircle,
  Loader2,
  AlertTriangle,
  Cpu,
  Info,
} from "@/components/ui/pixel-icon";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import {
  isOllamaRunning,
  startOllama,
  getMissingModels,
  pullModel,
  REQUIRED_MODELS,
  type PullProgress,
} from "@/lib/cli/ollama-manager";

type Step = "welcome" | "ollama" | "models" | "done";

interface ModelState {
  name: string;
  description: string;
  size: string;
  status: "pending" | "downloading" | "done" | "error";
  percent: number;
  statusText: string;
  error?: string;
}

const STORAGE_KEY = "toneclaw-setup-complete";

export function FirstRunWizard({ onComplete }: { onComplete: () => void }) {
  const [step, setStep] = useState<Step>("welcome");
  const [ollamaStatus, setOllamaStatus] = useState<"checking" | "starting" | "online" | "error">("checking");
  const [ollamaError, setOllamaError] = useState<string | null>(null);
  const [ollamaSkipped, setOllamaSkipped] = useState(false);
  const [models, setModels] = useState<ModelState[]>([]);
  const [pullingAll, setPullingAll] = useState(false);

  const checkAndStartOllama = useCallback(async () => {
    setOllamaStatus("checking");
    setOllamaError(null);

    if (await isOllamaRunning()) {
      setOllamaStatus("online");
      return;
    }

    setOllamaStatus("starting");
    const result = await startOllama();
    if (result.started) {
      setOllamaStatus("online");
    } else {
      setOllamaStatus("error");
      setOllamaError(result.error ?? null);
    }
  }, []);

  const checkModels = useCallback(async () => {
    const missing = await getMissingModels();
    const states: ModelState[] = REQUIRED_MODELS.map((m) => ({
      name: m.name,
      description: m.description,
      size: m.size,
      status: missing.some((miss) => miss.name === m.name) ? "pending" : "done",
      percent: missing.some((miss) => miss.name === m.name) ? 0 : 100,
      statusText: missing.some((miss) => miss.name === m.name)
        ? "Aguardando download"
        : "Instalado",
    }));
    setModels(states);

    if (states.every((m) => m.status === "done")) {
      setStep("done");
    }
  }, []);

  const pullAllModels = useCallback(async () => {
    setPullingAll(true);

    for (let i = 0; i < models.length; i++) {
      const model = models[i];
      if (model.status === "done") continue;

      setModels((prev) =>
        prev.map((m, idx) =>
          idx === i ? { ...m, status: "downloading", statusText: "Iniciando download..." } : m,
        ),
      );

      const result = await pullModel(model.name, (progress: PullProgress) => {
        setModels((prev) =>
          prev.map((m, idx) =>
            idx === i
              ? {
                  ...m,
                  percent: progress.percent,
                  statusText: progress.status || `${progress.percent}%`,
                }
              : m,
          ),
        );
      });

      if (result.success) {
        setModels((prev) =>
          prev.map((m, idx) =>
            idx === i
              ? { ...m, status: "done", percent: 100, statusText: "Instalado" }
              : m,
          ),
        );
      } else {
        setModels((prev) =>
          prev.map((m, idx) =>
            idx === i
              ? {
                  ...m,
                  status: "error",
                  statusText: "Erro no download",
                  error: result.error,
                }
              : m,
          ),
        );
      }
    }

    setPullingAll(false);

    setModels((prev) => {
      if (prev.every((m) => m.status === "done")) {
        setTimeout(() => setStep("done"), 500);
      }
      return prev;
    });
  }, [models]);

  useEffect(() => {
    if (step === "ollama") checkAndStartOllama();
    if (step === "models") checkModels();
  }, [step, checkAndStartOllama, checkModels]);

  function handleFinish() {
    if (typeof window !== "undefined") {
      localStorage.setItem(STORAGE_KEY, "1");
    }
    onComplete();
  }

  function handleSkipOllama() {
    setOllamaSkipped(true);
    setStep("done");
  }

  function handleProceedToModels() {
    setStep("models");
  }

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-background">
      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(hsl(var(--primary)/0.13)_2px,transparent_2px),linear-gradient(90deg,hsl(var(--primary)/0.13)_2px,transparent_2px)] bg-[size:30px_30px]" />

      <div className="relative z-10 w-full max-w-lg px-6">
        {/* Step indicator */}
        <div className="mb-6 flex justify-center gap-2">
          {(["welcome", "ollama", "models", "done"] as Step[]).map((s, i) => (
            <div
              key={s}
              className={cn(
                "h-1.5 w-8 rounded-none transition-none",
                (["welcome", "ollama", "models", "done"] as Step[]).indexOf(step) >= i
                  ? "bg-primary"
                  : "bg-muted",
              )}
            />
          ))}
        </div>

        {/* Welcome */}
        {step === "welcome" && (
          <div className="space-y-6 text-center animate-fade-in">
            <div className="mx-auto flex h-16 w-16 items-center justify-center border border-primary bg-background shadow-[4px_4px_0_hsl(var(--primary)/0.45)]">
              <img src="/brand/toneclaw-logo.png" alt="dora" className="pixelated h-14 w-14 object-contain" />
            </div>
            <div className="space-y-2">
              <h1 className="text-2xl font-bold text-foreground">
                Bem-vindo a dora
              </h1>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Seu assistente de IA local para desenvolvimento, ciencia de materiais e gestao de projetos.
                Vamos configurar tudo para voce comecar.
              </p>
            </div>
            <div className="grid grid-cols-3 gap-3 text-center">
              {[
                { label: "Chat com IA", desc: "Modelos locais e cloud" },
                { label: "Fine-Tuning", desc: "Treine com seus dados" },
                { label: "Integracoes", desc: "Email, tarefas, docs" },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-none border border-border p-3 space-y-1"
                >
                  <p className="text-xs font-medium text-foreground">{item.label}</p>
                  <p className="text-xs text-muted-foreground">{item.desc}</p>
                </div>
              ))}
            </div>
            <Button className="w-full" onClick={() => setStep("ollama")}>
              Comecar Configuracao
            </Button>
          </div>
        )}

        {/* Ollama Setup */}
        {step === "ollama" && (
          <div className="space-y-6 text-center animate-fade-in">
            <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-none border border-primary bg-primary/10">
              <Cpu className="h-8 w-8 text-primary" />
            </div>
            <div className="space-y-2">
              <h2 className="text-xl font-bold text-foreground">
                Configurando IA Local
              </h2>
              <p className="text-sm text-muted-foreground">
                Iniciando o Ollama para rodar modelos de IA no seu computador.
              </p>
            </div>

            <div className="rounded-none border border-border p-4 space-y-3">
              {ollamaStatus === "checking" && (
                <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Verificando Ollama...
                </div>
              )}
              {ollamaStatus === "starting" && (
                <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Iniciando Ollama (pode levar ate 30s)...
                </div>
              )}
              {ollamaStatus === "online" && (
                <div className="flex items-center justify-center gap-2 text-sm text-foreground">
                  <CheckCircle className="h-4 w-4 text-[hsl(var(--status-online))]" />
                  Ollama online e pronto
                </div>
              )}
              {ollamaStatus === "error" && (
                <div className="space-y-3">
                  <div className="flex items-center justify-center gap-2 text-sm text-destructive">
                    <AlertTriangle className="h-4 w-4" />
                    Nao foi possivel iniciar o Ollama automaticamente
                  </div>
                  {ollamaError && (
                    <p className="text-xs text-muted-foreground font-mono bg-muted rounded px-2 py-1 text-left max-h-16 overflow-auto">
                      {ollamaError}
                    </p>
                  )}
                  <div className="flex items-start gap-2 text-left rounded-none bg-primary/5 border border-primary/20 px-2.5 py-2">
                    <Info className="h-3.5 w-3.5 text-primary shrink-0 mt-0.5" />
                    <p className="text-xs text-muted-foreground">
                      Voce pode pular esta etapa e usar o <strong>Modo Demo</strong> (respostas de exemplo pre-gravadas, sem IA local). Instale o Ollama a qualquer momento para respostas reais e ilimitadas.
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={checkAndStartOllama}
                  >
                    Tentar Novamente
                  </Button>
                </div>
              )}
            </div>

            <div className="flex gap-2">
              <Button
                variant="outline"
                className="flex-1"
                onClick={() => setStep("welcome")}
                disabled={ollamaStatus === "starting" || ollamaStatus === "checking"}
              >
                Voltar
              </Button>
              {ollamaStatus === "error" ? (
                <>
                  <Button
                    variant="outline"
                    className="flex-1"
                    onClick={handleSkipOllama}
                  >
                    Pular
                  </Button>
                  <Button
                    className="flex-1"
                    onClick={handleProceedToModels}
                  >
                    Tentar mesmo assim
                  </Button>
                </>
              ) : (
                <Button
                  className="flex-1"
                  disabled={ollamaStatus !== "online"}
                  onClick={handleProceedToModels}
                >
                  Proximo
                </Button>
              )}
            </div>
          </div>
        )}

        {/* Model Downloads */}
        {step === "models" && (
          <div className="space-y-6 animate-fade-in">
            <div className="text-center space-y-2">
              <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-none border border-primary bg-primary/10">
                <Download className="h-8 w-8 text-primary" />
              </div>
              <h2 className="text-xl font-bold text-foreground">
                Baixando Modelos
              </h2>
              <p className="text-sm text-muted-foreground">
                Os modelos de IA serao baixados para o seu computador. Isso pode levar alguns minutos dependendo da sua conexao.
              </p>
            </div>

            <div className="space-y-2">
              {models.map((model) => (
                <div
                  key={model.name}
                  className="rounded-none border border-border p-3 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium truncate">{model.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {model.description} — {model.size}
                      </p>
                    </div>
                    <div className="shrink-0 ml-2">
                      {model.status === "done" && (
                        <CheckCircle className="h-4 w-4 text-[hsl(var(--status-online))]" />
                      )}
                      {model.status === "downloading" && (
                        <Loader2 className="h-4 w-4 animate-spin text-primary" />
                      )}
                      {model.status === "error" && (
                        <AlertTriangle className="h-4 w-4 text-destructive" />
                      )}
                      {model.status === "pending" && (
                        <Badge variant="outline" className="text-xs">
                          Pendente
                        </Badge>
                      )}
                    </div>
                  </div>

                  {(model.status === "downloading" || (model.status === "done" && model.percent > 0)) && (
                    <div className="space-y-1">
                      <div className="h-1.5 w-full rounded-none bg-muted overflow-hidden">
                        <div
                          className={cn(
                            "h-full rounded-none transition-none",
                            model.status === "done"
                              ? "bg-[hsl(var(--status-online))]"
                              : "bg-primary",
                          )}
                          style={{ width: `${model.percent}%` }}
                        />
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {model.statusText}
                      </p>
                    </div>
                  )}

                  {model.status === "error" && model.error && (
                    <p className="text-xs text-destructive">{model.error}</p>
                  )}
                </div>
              ))}

              {models.length === 0 && (
                <div className="flex items-center justify-center gap-2 py-4 text-sm text-muted-foreground">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Verificando modelos instalados...
                </div>
              )}
            </div>

            <div className="flex gap-2">
              <Button
                variant="outline"
                className="flex-1"
                onClick={() => setStep("ollama")}
                disabled={pullingAll}
              >
                Voltar
              </Button>
              {models.every((m) => m.status === "done") ? (
                <Button className="flex-1" onClick={() => setStep("done")}>
                  Proximo
                </Button>
              ) : (
                <>
                  <Button
                    variant="outline"
                    className="flex-1"
                    onClick={() => setStep("done")}
                    disabled={pullingAll}
                  >
                    Pular
                  </Button>
                  <Button
                    className="flex-1"
                    onClick={pullAllModels}
                    disabled={pullingAll}
                  >
                    {pullingAll ? (
                      <>
                        <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                        Baixando...
                      </>
                    ) : (
                      "Baixar Modelos"
                    )}
                  </Button>
                </>
              )}
            </div>
          </div>
        )}

        {/* Done */}
        {step === "done" && (
          <div className="space-y-6 text-center animate-fade-in">
            <div className={cn(
              "mx-auto flex h-16 w-16 items-center justify-center rounded-none border",
              ollamaSkipped ? "bg-[hsl(var(--status-warning))]/10" : "bg-[hsl(var(--status-online))]/10",
            )}>
              <CheckCircle className={cn(
                "h-8 w-8",
                ollamaSkipped ? "text-[hsl(var(--status-warning))]" : "text-[hsl(var(--status-online))]",
              )} />
            </div>

            <div className="space-y-2">
              <h2 className="text-xl font-bold text-foreground">
                {ollamaSkipped ? "Configuracao Parcial" : "Tudo Pronto!"}
              </h2>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {ollamaSkipped
                  ? "A dora esta pronta em Modo Demo: o chat responde com exemplos pre-gravados ate voce instalar o Ollama."
                  : "A dora esta configurada e pronta para uso."}
              </p>
            </div>

            <div className="rounded-none border border-border p-3 text-left space-y-2">
              <p className="text-xs font-medium text-foreground">Dicas rapidas:</p>
              <ul className="text-xs text-muted-foreground space-y-1">
                <li>
                  <strong>Chat:</strong> Inicie uma conversa com o assistente de IA na barra lateral.
                </li>
                {ollamaSkipped && (
                  <li>
                    <strong>Modo Demo:</strong> As respostas vem de um conjunto de exemplos pre-gravados. Instale o Ollama e reinicie para respostas reais e ilimitadas.
                  </li>
                )}
                <li>
                  <strong>Fine-Tuning:</strong> Personalize modelos com seus dados — use o botao &quot;Guia&quot; para instrucoes.
                </li>
              </ul>
            </div>

            <Button className="w-full" onClick={handleFinish}>
              Comecar a Usar
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

/** Check if setup wizard has been completed. */
export function isSetupComplete(): boolean {
  if (typeof window === "undefined") return true;
  return localStorage.getItem(STORAGE_KEY) === "1";
}
