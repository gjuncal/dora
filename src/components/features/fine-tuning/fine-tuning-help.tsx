"use client";

import { useState } from "react";
import { BookOpen, ChevronRight } from "@/components/ui/pixel-icon";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
  SheetDescription,
} from "@/components/ui/sheet";

interface Props {
  onTabChange?: (tab: string) => void;
}

function Section({
  title,
  tab,
  badge,
  children,
  onNavigate,
}: {
  title: string;
  tab: string;
  badge?: string;
  children: React.ReactNode;
  onNavigate?: (tab: string) => void;
}) {
  return (
    <details className="group border border-border rounded-none">
      <summary className="flex items-center gap-2 px-3 py-2.5 cursor-pointer select-none text-sm font-medium hover:bg-muted/50 rounded-none">
        <ChevronRight className="h-3.5 w-3.5 shrink-0 transition-none group-open:rotate-90" />
        <span className="flex-1">{title}</span>
        {badge && (
          <span className="text-xs px-1.5 py-0.5 rounded bg-muted text-muted-foreground">
            {badge}
          </span>
        )}
        {onNavigate && (
          <button
            className="text-xs text-primary hover:underline"
            onClick={(e) => {
              e.preventDefault();
              onNavigate(tab);
            }}
          >
            Ir para aba
          </button>
        )}
      </summary>
      <div className="px-3 pb-3 pt-1 text-xs text-muted-foreground space-y-2">
        {children}
      </div>
    </details>
  );
}

function MiniTable({ headers, rows }: { headers: string[]; rows: string[][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs border-collapse">
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h} className="text-left py-1 px-1.5 border-b border-border font-medium text-foreground">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => (
                <td key={j} className="py-1 px-1.5 border-b border-border/50">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function FineTuningHelp({ onTabChange }: Props) {
  const [open, setOpen] = useState(false);

  function handleNavigate(tab: string) {
    onTabChange?.(tab);
    setOpen(false);
  }

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger
        render={
          <Button variant="outline" size="sm" className="gap-1.5" />
        }
      >
        <BookOpen className="h-4 w-4" />
        <span className="hidden sm:inline">Guia</span>
      </SheetTrigger>
      <SheetContent side="right" className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>Guia: Fine-Tuning</SheetTitle>
          <SheetDescription>
            Personalize modelos de IA que rodam localmente via Ollama.
          </SheetDescription>
        </SheetHeader>

        {/* Overview */}
        <div className="px-4 pb-2">
          <div className="rounded-none bg-muted/50 p-3 text-xs text-muted-foreground space-y-1.5">
            <p className="font-medium text-foreground text-sm">Visao Geral</p>
            <p><strong>Customizar</strong> — rapido, sem GPU. Ajusta comportamento via Modelfile.</p>
            <p><strong>Personas</strong> — configuracoes reutilizaveis (prompt + parametros).</p>
            <p><strong>Datasets</strong> — transforma seu historico de chat em dados de treino.</p>
            <p><strong>Treinar</strong> — treinamento real com LoRA (requer GPU NVIDIA/AMD).</p>
          </div>
        </div>

        {/* Sections */}
        <div className="px-4 pb-4 space-y-2">
          {/* Customizar */}
          <Section title="Customizar" tab="customize" badge="sem GPU" onNavigate={handleNavigate}>
            <p>Cria modelos Ollama personalizados usando <strong>Modelfiles</strong> — arquivos de configuracao que definem comportamento sem treinamento.</p>

            <p className="font-medium text-foreground">Passo a passo:</p>
            <ol className="list-decimal list-inside space-y-1">
              <li><strong>Selecione o modelo base</strong> no dropdown (lista modelos do Ollama instalados).</li>
              <li><strong>Configure o System Prompt</strong> — descreve a persona do modelo. Use presets: Material Scientist, Developer ou Project Manager.</li>
              <li><strong>Ajuste os parametros</strong> — use os presets rapidos (Preciso, Equilibrado, Criativo) ou ajuste manualmente.</li>
              <li><strong>Revise o Modelfile</strong> gerado no preview.</li>
              <li><strong>Nomeie e crie</strong> — formato: <code className="bg-muted px-1 rounded">nome:tag</code> (ex: dora-materials:v1).</li>
            </ol>

            <p className="font-medium text-foreground mt-2">Parametros:</p>
            <MiniTable
              headers={["Parametro", "Baixo", "Padrao", "Alto"]}
              rows={[
                ["Temperature", "0.1-0.4 (preciso)", "1.0 (Gemma 4)", "1.0-1.5 (criativo)"],
                ["Top-K", "10-20 (focado)", "64 (Gemma 4)", "80-100 (diverso)"],
                ["Top-P", "0.5 (conservador)", "0.95 (Gemma 4)", "0.95 (livre)"],
                ["Repeat Penalty", "1.0 (sem)", "1.1", "1.5+ (agressivo)"],
              ]}
            />

            <p className="font-medium text-foreground mt-2">Combinacoes recomendadas:</p>
            <MiniTable
              headers={["Uso", "Temp", "Top-K", "Top-P", "Repeat"]}
              rows={[
                ["Codigo / tecnico", "0.2", "20", "0.5", "1.1"],
                ["Gemma 4 / geral", "1.0", "64", "0.95", "1.1"],
                ["Brainstorming", "1.2", "80", "0.95", "1.0"],
                ["Resumos / analises", "0.3", "30", "0.7", "1.2"],
              ]}
            />
          </Section>

          {/* Personas */}
          <Section title="Personas" tab="personas" onNavigate={handleNavigate}>
            <p>Configuracoes reutilizaveis que combinam system prompt + parametros. Podem ser carregadas na aba Customizar.</p>

            <p className="font-medium text-foreground">Passo a passo:</p>
            <ol className="list-decimal list-inside space-y-1">
              <li><strong>Crie uma persona</strong> — defina nome, descricao e system prompt.</li>
              <li><strong>Configure parametros</strong> opcionais (temperature, top-k, etc.).</li>
              <li><strong>Teste com mini chat</strong> — valide o comportamento antes de salvar.</li>
              <li><strong>Use no Customizar</strong> — suas personas aparecem no dropdown de presets do system prompt.</li>
            </ol>

            <p className="mt-2">
              <strong>Dica:</strong> Crie personas especializadas para cada tipo de tarefa (ex: &quot;Revisor de Codigo&quot;, &quot;Escritor Tecnico&quot;).
            </p>
          </Section>

          {/* Datasets */}
          <Section title="Datasets" tab="datasets" badge="sem GPU" onNavigate={handleNavigate}>
            <p>Transforma seu historico de conversas da dora em datasets de treinamento.</p>

            <p className="font-medium text-foreground">Passo a passo:</p>
            <ol className="list-decimal list-inside space-y-1">
              <li><strong>Filtre por role</strong> — Developer, Material Scientist, Project Manager ou Todos.</li>
              <li><strong>Valide a amostra</strong> — pares pergunta/resposta aparecem para revisao.</li>
              <li><strong>Escolha o formato</strong> de saida.</li>
              <li><strong>Ajuste opcoes</strong> — PII, dedup, system prompts, tool calls.</li>
              <li><strong>Gere o dataset</strong> — guarde o caminho para usar na aba Treinar.</li>
            </ol>

            <p className="font-medium text-foreground mt-2">Formatos:</p>
            <MiniTable
              headers={["Formato", "Quando usar"]}
              rows={[
                ["ShareGPT", "Unsloth, LLaMA Factory — mais compativel"],
                ["Alpaca", "Formato classico instrucao/resposta"],
                ["ChatML", "Formato OpenAI — compativel com muitas ferramentas"],
                ["Raw JSONL", "Processamento manual"],
              ]}
            />

            <p className="mt-2">
              <strong>Opcoes:</strong> Redact PII (mascara emails, IPs) e Deduplicar vem ligados por padrao. Max Amostras e util para testes rapidos.
            </p>
          </Section>

          {/* Treinar */}
          <Section title="Treinar" tab="train" badge="requer GPU" onNavigate={handleNavigate}>
            <p>Treinamento real com <strong>LoRA</strong> (Low-Rank Adaptation). Exporta modelo GGUF compativel com Ollama.</p>

            <div className="rounded-none bg-[hsl(var(--status-warning))]/10 border border-[hsl(var(--status-warning))]/30 px-2.5 py-2 text-[hsl(var(--status-warning))]">
              Requer GPU dedicada (NVIDIA com CUDA ou AMD), PyTorch, e o sidecar tuneclaw.
            </div>

            <p className="font-medium text-foreground">Pre-requisitos (Verificar Hardware):</p>
            <MiniTable
              headers={["Requisito", "Minimo"]}
              rows={[
                ["GPU dedicada", "NVIDIA (CUDA) ou AMD com VRAM suficiente"],
                ["Disco", "20 GB livres"],
                ["Python + PyTorch", "torch instalado"],
                ["Sidecar tuneclaw", "Compilado em build_sidecars/"],
              ]}
            />

            <p className="font-medium text-foreground mt-2">Configuracao de treino:</p>
            <MiniTable
              headers={["Campo", "Padrao", "O que faz"]}
              rows={[
                ["Modelo Base", "gemma4:e4b", "Alias local que resolve para o checkpoint oficial do Gemma 4 no treino/export"],
                ["LoRA Rank", "16", "Dimensao da adaptacao. Maior = mais capacidade, mais VRAM"],
                ["Learning Rate", "0.0002", "Taxa de aprendizado. Menor = mais estavel"],
                ["Epochs", "3", "Vezes que o modelo ve todo o dataset"],
                ["Batch Size", "2", "Amostras por passo. Maior = mais rapido, mais VRAM"],
              ]}
            />

            <p className="font-medium text-foreground mt-2">Interpretando o Loss:</p>
            <ul className="list-disc list-inside space-y-0.5">
              <li><strong>Diminuindo</strong> gradualmente = treino saudavel</li>
              <li><strong>Oscilando</strong> muito = reduza o learning rate</li>
              <li><strong>Estagnado</strong> = aumente rank ou epochs</li>
              <li><strong>Subindo</strong> = pare, reduza learning rate ou verifique dataset</li>
            </ul>

            <p className="mt-2">
              <strong>Apos o treino:</strong> Use &quot;Exportar GGUF&quot; para converter o adapter em formato compativel com Ollama.
            </p>
          </Section>

          {/* Troubleshooting */}
          <Section title="Resolucao de Problemas" tab="" badge="">
            <MiniTable
              headers={["Problema", "Solucao"]}
              rows={[
                ["Lista de modelos vazia", "Execute ollama serve no terminal"],
                ["Nenhuma conversa encontrada", "Use o chat primeiro, ou selecione 'Todos os roles'"],
                ["GPU nao detectada", "Atualize drivers NVIDIA e instale CUDA Toolkit"],
                ["Loss subindo", "Reduza learning rate para 0.0001"],
                ["Treino muito lento", "Aumente batch size ou use modelo menor"],
                ["Erro ao criar modelo", "Use apenas letras, numeros, hifens e : no nome"],
              ]}
            />
          </Section>
        </div>
      </SheetContent>
    </Sheet>
  );
}
