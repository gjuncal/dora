"use client";

import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { generateDataset } from "@/lib/cli/finetune";
import type { DatasetPreview, DatasetGenerateResult } from "@/lib/cli/finetune";

const FORMAT_LABELS: Record<string, string> = {
  sharegpt: "ShareGPT (Unsloth/LLaMA Factory)",
  alpaca:   "Alpaca",
  chatml:   "ChatML (OpenAI)",
  jsonl:    "Raw JSONL",
};

interface Props {
  datasetRole: string;
  preview: DatasetPreview | null;
  previewLoading: boolean;
  onRoleChange: (role: string) => void;
  onDatasetGenerated?: (path: string, entries: number) => void;
}

export function DatasetsTab({ datasetRole, preview, previewLoading, onRoleChange, onDatasetGenerated }: Props) {
  const [format, setFormat] = useState<"sharegpt" | "alpaca" | "chatml" | "jsonl">("sharegpt");
  const [redactPii, setRedactPii] = useState(true);
  const [dedupe, setDedupe] = useState(true);
  const [includeSystem, setIncludeSystem] = useState(false);
  const [includeToolCalls, setIncludeToolCalls] = useState(true);
  const [approvedOnly, setApprovedOnly] = useState(true);
  const [maxSamples, setMaxSamples] = useState("");
  const [output, setOutput] = useState("");
  const [status, setStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [result, setResult] = useState<DatasetGenerateResult | null>(null);

  async function handleGenerate() {
    setStatus("loading");
    setResult(null);
    const res = await generateDataset({
      role: datasetRole || undefined,
      format,
      output: output || undefined,
      maxSamples: maxSamples ? parseInt(maxSamples) : undefined,
      redactPii,
      dedupe,
      includeSystem,
      includeToolCalls,
      approvedOnly,
      requireApproved: approvedOnly,
    });
    setResult(res);
    setStatus(res.generated ? "success" : "error");
    if (res.generated && res.path) {
      onDatasetGenerated?.(res.path, res.entries);
    }
  }

  return (
    <div className="space-y-4">
      {/* Data Source */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Fonte de Dados</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1.5">
            <Label className="text-xs">Role</Label>
            <select
              className="w-full h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              value={datasetRole}
              onChange={(e) => onRoleChange(e.target.value)}
            >
              <option value="">Todos os roles</option>
              <option value="matue">Matue</option>
              <option value="developer">Developer</option>
              <option value="material-scientist">Material Scientist</option>
              <option value="project-manager">Project Manager</option>
            </select>
          </div>

          {previewLoading && (
            <p className="text-xs text-muted-foreground">Carregando historico...</p>
          )}
          {preview && !previewLoading && (
            <>
              <div className="flex items-center gap-2">
                <Badge variant="secondary" className="text-xs">{preview.count} entradas</Badge>
                {preview.date_range?.from && (
                  <span className="text-xs text-muted-foreground">
                    {new Date(preview.date_range.from).toLocaleDateString()} –{" "}
                    {new Date(preview.date_range.to ?? preview.date_range.from).toLocaleDateString()}
                  </span>
                )}
              </div>
              {preview.sample.length > 0 && (
                <div className="space-y-1.5">
                  <p className="text-xs text-muted-foreground font-medium">Amostra</p>
                  <div className="space-y-1 max-h-40 overflow-y-auto">
                    {preview.sample.map((entry, i) => (
                      <div key={i} className="bg-muted rounded-none p-2 text-xs space-y-0.5">
                        <p className="text-foreground/70 truncate"><span className="font-medium">U:</span> {entry.user}</p>
                        <p className="text-foreground/50 truncate"><span className="font-medium">A:</span> {entry.assistant}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {preview.count === 0 && (
                <p className="text-xs text-muted-foreground">Nenhuma conversa encontrada para este role.</p>
              )}
            </>
          )}
        </CardContent>
      </Card>

      {/* Configuration */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Configuracao</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label className="text-xs">Formato de Saida</Label>
            <select
              className="w-full h-9 rounded-none border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              value={format}
              onChange={(e) => setFormat(e.target.value as typeof format)}
            >
              {Object.entries(FORMAT_LABELS).map(([val, label]) => (
                <option key={val} value={val}>{label}</option>
              ))}
            </select>
          </div>

          <div className="space-y-2">
            {[
              { id: "redact", label: "Redact PII", desc: "Mascara emails, IPs e caminhos", value: redactPii, set: setRedactPii },
              { id: "dedupe", label: "Deduplicar", desc: "Remove entradas duplicadas", value: dedupe, set: setDedupe },
              { id: "system", label: "Incluir system prompt", desc: "Adiciona system prompt ao dataset", value: includeSystem, set: setIncludeSystem },
              { id: "tools", label: "Incluir tool calls", desc: "Inclui turnos de ferramentas no ShareGPT/ChatML", value: includeToolCalls, set: setIncludeToolCalls },
              { id: "approved", label: "Approved only", desc: "Usa apenas conversas aprovadas para treino", value: approvedOnly, set: setApprovedOnly },
            ].map(({ id, label, desc, value, set }) => (
              <label key={id} className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={value}
                  onChange={(e) => set(e.target.checked)}
                  className="mt-0.5 accent-primary"
                />
                <div>
                  <p className="text-xs font-medium">{label}</p>
                  <p className="text-xs text-muted-foreground">{desc}</p>
                </div>
              </label>
            ))}
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs">Max. Amostras (opcional)</Label>
            <Input
              type="number"
              placeholder="Sem limite"
              value={maxSamples}
              onChange={(e) => setMaxSamples(e.target.value)}
              className="text-sm"
              min={1}
            />
          </div>
        </CardContent>
      </Card>

      {/* Generate */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Gerar Dataset</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1.5">
            <Label className="text-xs">Caminho de Saida (opcional)</Label>
            <Input
              placeholder="agent/datasets/ (padrao)"
              value={output}
              onChange={(e) => setOutput(e.target.value)}
              className="font-mono text-xs"
            />
          </div>

          {status === "loading" && (
            <div className="flex items-center gap-2">
              <div className="h-1.5 flex-1 bg-muted rounded-none overflow-hidden">
                <div className="h-full bg-primary animate-pulse rounded-none w-1/2" />
              </div>
              <span className="text-xs text-muted-foreground">Gerando...</span>
            </div>
          )}

          {status === "success" && result && (
            <div className="bg-muted rounded-none p-3 space-y-1.5">
              <div className="flex gap-2 flex-wrap">
                <Badge variant="secondary" className="text-xs">{result.entries} entradas</Badge>
                <Badge variant="outline" className="text-xs">{(result.size_bytes / 1024).toFixed(1)} KB</Badge>
              </div>
              <p className="text-xs font-mono text-muted-foreground break-all">{result.path}</p>
            </div>
          )}

          {status === "error" && (
            <p className="text-xs text-destructive">{result?.error ?? "Erro ao gerar dataset."}</p>
          )}

          <Button
            className="w-full"
            disabled={status === "loading" || !preview || preview.count === 0}
            onClick={handleGenerate}
          >
            {status === "loading" ? "Gerando..." : "Gerar Dataset"}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
