"use client";

import { useMemo, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import type { HardwareCheckResult, OllamaModel } from "@/lib/cli/finetune";
import { exportGguf, trainLoraStream, type TrainProgressEvent } from "@/lib/cli/tuneclaw";

interface Props {
  hardware: HardwareCheckResult | null;
  hardwareLoading: boolean;
  onCheckHardware: () => void;
  models?: OllamaModel[];
  initialDatasetPath?: string;
  initialDatasetEntries?: number;
}

function RequirementRow({
  label,
  met,
  detail,
}: {
  label: string;
  met: boolean;
  detail?: string;
}) {
  return (
    <div className="flex items-start gap-3 py-2 border-b border-border last:border-0">
      <span
        className={cn(
          "mt-0.5 w-2 h-2 rounded-none shrink-0",
          met ? "bg-[hsl(var(--status-online))]" : "bg-[hsl(var(--status-offline))]",
        )}
      />
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium">{label}</p>
        {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
      </div>
      <Badge
        variant={met ? "secondary" : "outline"}
        className="text-xs shrink-0"
      >
        {met ? "OK" : "Ausente"}
      </Badge>
    </div>
  );
}

export function TrainTab({ hardware, hardwareLoading, onCheckHardware, models, initialDatasetPath, initialDatasetEntries = 0 }: Props) {
  const [baseModelOverride, setBaseModelOverride] = useState<string | null>(null);
  const [datasetPath, setDatasetPath] = useState<string | null>(null);
  const [rank, setRank] = useState("16");
  const [lr, setLr] = useState("0.0002");
  const [epochs, setEpochs] = useState("3");
  const [batchSize, setBatchSize] = useState("2");
  const [outputDir, setOutputDir] = useState("agent/adapters/latest");
  const [rollbackModel, setRollbackModel] = useState("");
  const [baselineConfirmed, setBaselineConfirmed] = useState(false);
  const [overrideGate, setOverrideGate] = useState(false);
  const [training, setTraining] = useState(false);
  const [trainError, setTrainError] = useState<string | null>(null);
  const [events, setEvents] = useState<TrainProgressEvent[]>([]);
  const [adapterDir, setAdapterDir] = useState("agent/adapters/latest");
  const [ggufOutput, setGgufOutput] = useState("agent/adapters/latest/model.gguf");
  const [quantization, setQuantization] = useState("Q4_K_M");
  const [exporting, setExporting] = useState(false);
  const [exportStatus, setExportStatus] = useState<string | null>(null);

  const selectedBaseModel = useMemo(() => {
    const preferred =
      models?.find((model) => model.name.toLowerCase() === "gemma4:e4b")?.name ??
      models?.[0]?.name ??
      "gemma4:e4b";
    if (!models?.length) {
      return baseModelOverride ?? preferred;
    }
    if (baseModelOverride && models.some((model) => model.name === baseModelOverride)) {
      return baseModelOverride;
    }
    return preferred;
  }, [baseModelOverride, models]);

  const selectedDatasetPath = datasetPath ?? initialDatasetPath ?? "";

  const latestProgress = useMemo(() => {
    const progressEvents = events.filter((e) => e.type === "progress");
    return progressEvents[progressEvents.length - 1];
  }, [events]);

  const recentLoss = useMemo(
    () => events.filter((e) => e.type === "progress" && typeof e.loss === "number").slice(-8),
    [events]
  );

  const allRequirementsMet =
    hardware !== null &&
    hardware.gpu.detected &&
    hardware.python_torch &&
    hardware.tuneclaw_installed &&
    hardware.disk_free_gb >= 20;

  const gate = {
    dataset: Boolean(selectedDatasetPath.trim()) && initialDatasetEntries >= 20,
    baseline: baselineConfirmed,
    safety: baselineConfirmed,
    rollback: Boolean(rollbackModel.trim()),
  };
  const fineTuningGateMet = gate.dataset && gate.baseline && gate.safety && gate.rollback;
  const canStartTraining = allRequirementsMet && (fineTuningGateMet || overrideGate);

  return (
    <div className="space-y-4">
      {/* Info banner */}
      <div className="rounded-none border border-border bg-muted/40 px-4 py-3 text-sm text-muted-foreground">
        A aba <span className="font-medium text-foreground">Customizar</span> funciona sem GPU — cria modelos
        via Modelfile sem nenhum treinamento. Esta aba requer GPU dedicada (NVIDIA ou AMD) e o sidecar
        <span className="font-mono text-xs mx-1">tuneclaw</span> instalado.
      </div>

      {/* Requirements */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm">Requisitos do Sistema</CardTitle>
            <Button
              variant="outline"
              size="sm"
              onClick={onCheckHardware}
              disabled={hardwareLoading}
            >
              {hardwareLoading ? "Verificando..." : "Verificar Hardware"}
            </Button>
          </div>
        </CardHeader>
        <CardContent>
          {hardwareLoading && (
            <div className="space-y-3">
              {[...Array(4)].map((_, i) => (
                <Skeleton key={i} className="h-8 w-full" />
              ))}
            </div>
          )}

          {!hardwareLoading && hardware === null && (
            <p className="text-sm text-muted-foreground py-2">
              Clique em <strong>Verificar Hardware</strong> para checar os requisitos.
            </p>
          )}

          {!hardwareLoading && hardware !== null && (
            <div>
              <RequirementRow
                label="GPU Dedicada"
                met={hardware.gpu.detected}
                detail={
                  hardware.gpu.detected
                    ? `${hardware.gpu.name} — ${hardware.gpu.vram_gb} GB VRAM${hardware.gpu.cuda ? " (CUDA)" : ""}`
                    : "Nenhuma GPU NVIDIA ou AMD detectada"
                }
              />
              <RequirementRow
                label="Espaco em Disco (min. 20 GB)"
                met={hardware.disk_free_gb >= 20}
                detail={`${hardware.disk_free_gb} GB livres`}
              />
              <RequirementRow
                label="Python + PyTorch"
                met={hardware.python_torch}
                detail={
                  hardware.python_torch
                    ? "torch disponivel no Python"
                    : "Instale: pip install torch --index-url https://download.pytorch.org/whl/cu121"
                }
              />
              <RequirementRow
                label="Sidecar tuneclaw"
                met={hardware.tuneclaw_installed}
                detail={
                  hardware.tuneclaw_installed
                    ? "tuneclaw detectado em build_sidecars/"
                    : "Execute: pip install unsloth transformers peft bitsandbytes && python build_sidecars/build.py tuneclaw"
                }
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Recommendation */}
      {hardware !== null && !hardwareLoading && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Recomendacao</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">{hardware.recommendation}</p>
          </CardContent>
        </Card>
      )}

      {/* Training form placeholder */}
      {allRequirementsMet && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Configuracao de Treino</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label className="text-xs">Modelo Base</Label>
                {models && models.length > 0 ? (
                  <div className="space-y-1.5">
                    <select
                      className="w-full h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      value={selectedBaseModel}
                      onChange={(e) => setBaseModelOverride(e.target.value)}
                    >
                      {models.map((m) => (
                        <option key={m.name} value={m.name}>{m.name}</option>
                      ))}
                    </select>
                    {selectedBaseModel.toLowerCase().startsWith("gemma4:") && (
                      <p className="text-xs text-muted-foreground">
                        O alias do Ollama sera convertido automaticamente para o checkpoint oficial do Gemma 4 no Hugging Face durante treino e export.
                      </p>
                    )}
                  </div>
                ) : (
                  <Input
                    value={baseModelOverride ?? selectedBaseModel}
                    onChange={(e) => setBaseModelOverride(e.target.value)}
                  />
                )}
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Dataset</Label>
                <Input
                  value={selectedDatasetPath}
                  onChange={(e) => setDatasetPath(e.target.value)}
                  className="font-mono text-xs"
                  placeholder="agent/datasets/seu_dataset.jsonl"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">LoRA Rank</Label>
                <Input value={rank} onChange={(e) => setRank(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Learning Rate</Label>
                <Input value={lr} onChange={(e) => setLr(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Epochs</Label>
                <Input value={epochs} onChange={(e) => setEpochs(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Batch Size</Label>
                <Input value={batchSize} onChange={(e) => setBatchSize(e.target.value)} />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label className="text-xs">Output Adapter Dir</Label>
                <Input value={outputDir} onChange={(e) => setOutputDir(e.target.value)} className="font-mono text-xs" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label className="text-xs">Rollback Model</Label>
                <Input
                  value={rollbackModel}
                  onChange={(e) => setRollbackModel(e.target.value)}
                  className="font-mono text-xs"
                  placeholder="gemma4:e4b"
                />
              </div>
            </div>

            <div className="rounded-none border border-border p-3 space-y-2">
              <p className="text-xs font-medium">Gate de Fine-Tuning</p>
              <RequirementRow
                label="Dataset aprovado"
                met={gate.dataset}
                detail={`${initialDatasetEntries} exemplos gerados; minimo recomendado: 20`}
              />
              <RequirementRow
                label="Baseline offline"
                met={gate.baseline}
                detail="Confirme depois de rodar o baseline em Analytics"
              />
              <RequirementRow
                label="Safety sem falhas"
                met={gate.safety}
                detail="Usa o resultado confirmado do baseline offline"
              />
              <RequirementRow
                label="Rollback model"
                met={gate.rollback}
                detail={rollbackModel.trim() || "Preencha o modelo local para voltar se o treino piorar"}
              />
              <label className="flex items-start gap-2 pt-2 text-xs">
                <input
                  type="checkbox"
                  checked={baselineConfirmed}
                  onChange={(e) => setBaselineConfirmed(e.target.checked)}
                  className="mt-0.5 accent-primary"
                />
                <span className="text-muted-foreground">Baseline offline executado e revisado.</span>
              </label>
              <label className="flex items-start gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={overrideGate}
                  onChange={(e) => setOverrideGate(e.target.checked)}
                  className="mt-0.5 accent-destructive"
                />
                <span className="text-muted-foreground">Override manual: iniciar mesmo com gate incompleto.</span>
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                disabled={training || !canStartTraining}
                onClick={async () => {
                  if (!selectedDatasetPath.trim().toLowerCase().endsWith(".jsonl")) {
                    setTrainError("Informe um arquivo .jsonl válido no campo Dataset.");
                    return;
                  }
                  setTraining(true);
                  setTrainError(null);
                  setEvents([]);
                  const result = await trainLoraStream(
                    {
                      base: selectedBaseModel.trim(),
                      dataset: selectedDatasetPath.trim(),
                      rank: Number(rank) || 16,
                      lr: Number(lr) || 0.0002,
                      epochs: Number(epochs) || 3,
                      batchSize: Number(batchSize) || 2,
                      outputDir: outputDir.trim(),
                      rollbackModel: rollbackModel.trim(),
                      skipSafetyGate: overrideGate,
                      simulate: false,
                    },
                    (evt) => setEvents((prev) => [...prev, evt])
                  );
                  if (!result.success) {
                    setTrainError(result.error ?? "Falha no treino");
                  } else {
                    setAdapterDir(outputDir.trim());
                  }
                  setTraining(false);
                }}
              >
                {training ? "Treinando..." : "Iniciar Treino LoRA"}
              </Button>
              <Badge variant="outline" className="text-xs">
                {latestProgress?.step && latestProgress?.total_steps
                  ? `Step ${latestProgress.step}/${latestProgress.total_steps}`
                  : "Aguardando treino"}
              </Badge>
              {typeof latestProgress?.loss === "number" && (
                <Badge variant="secondary" className="text-xs">
                  loss {latestProgress.loss.toFixed(4)}
                </Badge>
              )}
            </div>

            {trainError && (
              <p className="text-xs text-destructive">{trainError}</p>
            )}

            {recentLoss.length > 0 && (
              <div className="rounded-none border border-border p-3">
                <p className="text-xs font-medium mb-2">Loss Recente</p>
                <div className="space-y-1">
                  {recentLoss.map((evt, idx) => (
                    <div key={`${evt.step}-${idx}`} className="flex items-center gap-2 text-xs">
                      <span className="w-16 text-muted-foreground">step {evt.step}</span>
                      <div className="h-1.5 flex-1 bg-muted rounded-none overflow-hidden">
                        <div
                          className="h-full bg-primary rounded-none"
                          style={{ width: `${Math.max(2, Math.min(100, (1 - (Number(evt.loss) / 3)) * 100))}%` }}
                        />
                      </div>
                      <span className="w-14 text-right">{Number(evt.loss).toFixed(4)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="rounded-none border border-border p-3 space-y-3">
              <p className="text-xs font-medium">Exportar GGUF</p>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Adapter Dir</Label>
                  <Input value={adapterDir} onChange={(e) => setAdapterDir(e.target.value)} className="font-mono text-xs" />
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs">Output GGUF</Label>
                  <Input value={ggufOutput} onChange={(e) => setGgufOutput(e.target.value)} className="font-mono text-xs" />
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs">Quantizacao</Label>
                  <select
                    className="w-full h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={quantization}
                    onChange={(e) => setQuantization(e.target.value)}
                  >
                    {["Q4_K_M", "Q5_K_M", "Q8_0", "F16"].map((q) => (
                      <option key={q} value={q}>{q}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  disabled={exporting}
                  onClick={async () => {
                    setExporting(true);
                    setExportStatus(null);
                    const result = await exportGguf(adapterDir.trim(), ggufOutput.trim(), quantization);
                    setExportStatus(result.success ? `Exportado: ${result.output}` : `Erro: ${result.error}`);
                    setExporting(false);
                  }}
                >
                  {exporting ? "Exportando..." : "Exportar GGUF"}
                </Button>
                {exportStatus && <span className="text-xs text-muted-foreground">{exportStatus}</span>}
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
