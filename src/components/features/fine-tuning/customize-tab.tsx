"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "@/components/ui/pixel-icon";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { createModelfile, previewModelfile } from "@/lib/cli/finetune";
import type { ModelfileParams, OllamaModel } from "@/lib/cli/finetune";
import { DEFAULT_PARAMS } from "@/lib/hooks/use-finetune";
import type { Persona } from "@/lib/hooks/use-personas";

const SYSTEM_PRESETS: Record<string, string> = {
  "material-scientist": "You are an expert in computational materials science and atomistic simulations.",
  "developer": "You are a senior software engineer. Write clean, production-quality code.",
  "project-manager": "You are a project manager. Prioritize tasks, track deadlines, and communicate clearly.",
};

const PARAM_TOOLTIPS: Record<string, string> = {
  temperature: "Criatividade das respostas. Valores baixos (0.1-0.4) = mais deterministico. Para Gemma 4, 1.0 e o baseline recomendado.",
  topK: "Quantos tokens o modelo considera a cada passo. Menor = mais focado. Para Gemma 4, 64 e um bom ponto de partida.",
  topP: "Probabilidade acumulada dos tokens considerados. Para Gemma 4, 0.95 e o baseline recomendado.",
  repeatPenalty: "Penaliza repeticoes. Valores acima de 1.0 reduzem loops.",
  numCtx: "Tamanho da janela de contexto em tokens. 4096 e padrao, 8192 para conversas longas.",
};

const PARAM_PRESETS = [
  { label: "Preciso",     temperature: "0.2", topK: "20", topP: "0.5", repeatPenalty: "1.2" },
  { label: "Gemma 4",     temperature: "1.0", topK: "64", topP: "0.95", repeatPenalty: "1.1" },
  { label: "Criativo",    temperature: "1.2", topK: "80", topP: "0.95", repeatPenalty: "1.0" },
];

interface Props {
  models: OllamaModel[];
  modelsLoading: boolean;
  params: ModelfileParams;
  customModelName: string;
  onRefreshModels: () => void;
  onParamChange: <K extends keyof ModelfileParams>(key: K, value: ModelfileParams[K]) => void;
  onModelNameChange: (name: string) => void;
  userPersonas?: Persona[];
}

export function CustomizeTab({
  models, modelsLoading, params, customModelName,
  onRefreshModels, onParamChange, onModelNameChange, userPersonas,
}: Props) {
  const [modelfileText, setModelfileText] = useState("");
  const [status, setStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [statusMsg, setStatusMsg] = useState("");
  const displayedModelfileText = params.base ? modelfileText : "";

  // Regenerate preview whenever params change
  useEffect(() => {
    if (!params.base) return;
    let cancelled = false;
    previewModelfile(params).then((r) => {
      if (!cancelled && r) setModelfileText(r.modelfile);
    });
    return () => { cancelled = true; };
  }, [params]);

  const handleCreate = useCallback(async () => {
    if (!customModelName.trim() || !params.base) return;
    setStatus("loading");
    const result = await createModelfile(customModelName.trim(), params);
    if (result.created) {
      setStatus("success");
      setStatusMsg(`Modelo "${result.model}" criado com sucesso.`);
      onRefreshModels();
    } else {
      setStatus("error");
      setStatusMsg(result.error ?? "Erro desconhecido.");
    }
  }, [customModelName, params, onRefreshModels]);

  return (
    <TooltipProvider>
      <div className="space-y-4">
        {/* Ollama warning */}
        {models.length === 0 && !modelsLoading && (
          <div className="rounded-none border border-[hsl(var(--status-warning))]/40 bg-[hsl(var(--status-warning))]/5 px-4 py-3 text-sm text-[hsl(var(--status-warning))]">
            Ollama nao detectado. Inicie com <code className="font-mono text-xs bg-[hsl(var(--status-warning))]/10 px-1 py-0.5 rounded-none">ollama serve</code> e recarregue.
          </div>
        )}

        {/* Base Model */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Modelo Base</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex gap-2 items-center">
              <select
                className="flex-1 h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={params.base}
                onChange={(e) => onParamChange("base", e.target.value)}
                disabled={modelsLoading}
              >
                {models.length === 0 && <option value="">Nenhum modelo encontrado</option>}
                {models.map((m) => (
                  <option key={m.name} value={m.name}>{m.name}</option>
                ))}
              </select>
              <Button variant="ghost" size="icon" onClick={onRefreshModels} disabled={modelsLoading}>
                <RefreshCw className={`h-4 w-4 ${modelsLoading ? "animate-spin" : ""}`} />
              </Button>
            </div>
            {params.base && (() => {
              const m = models.find((x) => x.name === params.base);
              return m ? (
                <div className="space-y-2">
                  <div className="flex gap-2">
                    <Badge variant="secondary" className="text-xs">{m.size_gb} GB</Badge>
                    {m.quantization && <Badge variant="outline" className="text-xs">{m.quantization}</Badge>}
                    {m.family && <Badge variant="outline" className="text-xs">{m.family}</Badge>}
                  </div>
                  {params.base.toLowerCase().startsWith("gemma4:") && (
                    <p className="text-xs text-muted-foreground">
                      Para treino/export, aliases do Ollama como <code className="font-mono">gemma4:e4b</code> sao
                      resolvidos automaticamente para o checkpoint oficial do Hugging Face correspondente.
                    </p>
                  )}
                </div>
              ) : null;
            })()}
          </CardContent>
        </Card>

        {/* System Prompt */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm">System Prompt</CardTitle>
              <select
                className="h-7 rounded-none border border-input bg-background px-2 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value=""
                onChange={(e) => {
                  const val = e.target.value;
                  if (!val) return;
                  if (val.startsWith("persona:")) {
                    const persona = userPersonas?.find((p) => p.id === val.slice(8));
                    if (persona) {
                      onParamChange("system", persona.systemPrompt);
                      if (persona.params) {
                        (Object.entries(persona.params) as Array<[keyof ModelfileParams, string]>).forEach(
                          ([k, v]) => { if (v) onParamChange(k, v); }
                        );
                      }
                    }
                  } else {
                    onParamChange("system", SYSTEM_PRESETS[val]);
                  }
                }}
              >
                <option value="">Carregar preset...</option>
                <option value="material-scientist">Material Scientist</option>
                <option value="developer">Developer</option>
                <option value="project-manager">Project Manager</option>
                {userPersonas && userPersonas.length > 0 && (
                  <>
                    <option disabled>───</option>
                    {userPersonas.map((p) => (
                      <option key={p.id} value={`persona:${p.id}`}>{p.name}</option>
                    ))}
                  </>
                )}
              </select>
            </div>
          </CardHeader>
          <CardContent>
            <Textarea
              placeholder="Descreva a persona do modelo. Deixe em branco para usar o padrao do modelo base."
              value={params.system ?? ""}
              onChange={(e) => onParamChange("system", e.target.value)}
              className="min-h-24 font-mono text-xs resize-y"
            />
          </CardContent>
        </Card>

        {/* Parameters */}
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm">Parametros</CardTitle>
              <div className="flex items-center gap-1.5">
                {PARAM_PRESETS.map((preset) => (
                  <Button
                    key={preset.label}
                    variant="outline"
                    size="sm"
                    className="h-6 px-2 text-xs"
                    onClick={() => {
                      onParamChange("temperature", preset.temperature);
                      onParamChange("topK", preset.topK);
                      onParamChange("topP", preset.topP);
                      onParamChange("repeatPenalty", preset.repeatPenalty);
                    }}
                  >
                    {preset.label}
                  </Button>
                ))}
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-xs text-muted-foreground"
                  onClick={() => {
                    (Object.keys(DEFAULT_PARAMS) as Array<keyof typeof DEFAULT_PARAMS>).forEach((key) => {
                      if (key !== "base" && key !== "system") {
                        onParamChange(key, DEFAULT_PARAMS[key]!);
                      }
                    });
                  }}
                >
                  Resetar
                </Button>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {(
                [
                  { key: "temperature", label: "Temperature", min: 0, max: 2, step: 0.05 },
                  { key: "topK",        label: "Top-K",       min: 1, max: 100, step: 1 },
                  { key: "topP",        label: "Top-P",       min: 0, max: 1, step: 0.05 },
                  { key: "repeatPenalty", label: "Repeat Penalty", min: 1, max: 2, step: 0.05 },
                ] as const
              ).map(({ key, label, min, max, step }) => (
                <div key={key} className="space-y-1.5">
                  <div className="flex items-center gap-1.5">
                    <Label className="text-xs">{label}</Label>
                    <Tooltip>
                      <TooltipTrigger className="text-muted-foreground text-xs cursor-help">(?)</TooltipTrigger>
                      <TooltipContent side="top" className="max-w-52 text-xs">{PARAM_TOOLTIPS[key]}</TooltipContent>
                    </Tooltip>
                    <span className="ml-auto text-xs text-muted-foreground font-mono">{params[key]}</span>
                  </div>
                  <input
                    type="range"
                    min={min} max={max} step={step}
                    value={params[key] ?? ""}
                    onChange={(e) => onParamChange(key, e.target.value)}
                    className="w-full accent-primary"
                  />
                </div>
              ))}
              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5">
                  <Label className="text-xs">Context Length</Label>
                  <Tooltip>
                    <TooltipTrigger className="text-muted-foreground text-xs cursor-help">(?)</TooltipTrigger>
                    <TooltipContent side="top" className="max-w-52 text-xs">{PARAM_TOOLTIPS.numCtx}</TooltipContent>
                  </Tooltip>
                </div>
                <select
                  className="w-full h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  value={params.numCtx ?? "4096"}
                  onChange={(e) => onParamChange("numCtx", e.target.value)}
                >
                  {["2048", "4096", "8192", "16384", "32768"].map((v) => (
                    <option key={v} value={v}>{Number(v).toLocaleString()} tokens</option>
                  ))}
                </select>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Preview & Create */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Preview & Criar Modelo</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {displayedModelfileText && (
              <pre className="bg-muted rounded-none p-3 font-mono text-xs overflow-auto max-h-48 whitespace-pre-wrap">
                {displayedModelfileText}
              </pre>
            )}
            <div className="space-y-2">
              <Label className="text-xs">Nome do Modelo Customizado</Label>
              <Input
                placeholder="ex: meu-modelo:latest"
                value={customModelName}
                onChange={(e) => onModelNameChange(e.target.value)}
                className="font-mono text-sm"
              />
              <p className="text-xs text-muted-foreground">
                Use letras, numeros, hifens e dois-pontos. Ex: dora-materials:v1
              </p>
            </div>
            {status === "success" && (
              <Badge variant="secondary" className="text-xs">{statusMsg}</Badge>
            )}
            {status === "error" && (
              <p className="text-xs text-destructive">{statusMsg}</p>
            )}
            <Button
              className="w-full"
              disabled={!params.base || !customModelName.trim() || status === "loading"}
              onClick={handleCreate}
            >
              {status === "loading" ? "Criando..." : "Criar Modelo"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </TooltipProvider>
  );
}
