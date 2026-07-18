"use client";

import { useCallback, useRef, useState } from "react";
import { Plus, Pencil, Trash2, MessageSquare, Loader2 } from "@/components/ui/pixel-icon";
import { EmptyState } from "@/components/ui/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { usePersonas, type Persona } from "@/lib/hooks/use-personas";
import type { ModelfileParams } from "@/lib/cli/finetune";
import { execToolStreamInteractive, type ExecStreamHandle } from "@/lib/cli/executor";
import { parseStreamBuffer } from "@/lib/hooks/use-chat";

type EditState = {
  name: string;
  description: string;
  systemPrompt: string;
  temperature: string;
  topK: string;
  topP: string;
  repeatPenalty: string;
};

const EMPTY_FORM: EditState = {
  name: "",
  description: "",
  systemPrompt: "",
  temperature: "",
  topK: "",
  topP: "",
  repeatPenalty: "",
};

function formToPersonaData(form: EditState) {
  const params: Partial<ModelfileParams> = {};
  if (form.temperature) params.temperature = form.temperature;
  if (form.topK) params.topK = form.topK;
  if (form.topP) params.topP = form.topP;
  if (form.repeatPenalty) params.repeatPenalty = form.repeatPenalty;

  return {
    name: form.name.trim(),
    description: form.description.trim(),
    systemPrompt: form.systemPrompt.trim(),
    params: Object.keys(params).length > 0 ? params : undefined,
  };
}

function personaToForm(persona: Persona): EditState {
  return {
    name: persona.name,
    description: persona.description,
    systemPrompt: persona.systemPrompt,
    temperature: persona.params?.temperature ?? "",
    topK: persona.params?.topK ?? "",
    topP: persona.params?.topP ?? "",
    repeatPenalty: persona.params?.repeatPenalty ?? "",
  };
}

export function PersonasTab() {
  const { personas, createPersona, updatePersona, deletePersona } = usePersonas();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [form, setForm] = useState<EditState>(EMPTY_FORM);

  // Mini chat test state
  const [testPrompt, setTestPrompt] = useState("");
  const [testResponse, setTestResponse] = useState("");
  const [isTesting, setIsTesting] = useState(false);
  const testHandleRef = useRef<ExecStreamHandle | null>(null);

  const setField = useCallback(<K extends keyof EditState>(key: K, value: EditState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  }, []);

  const handleSave = useCallback(() => {
    const data = formToPersonaData(form);
    if (!data.name || !data.systemPrompt) return;

    if (editingId) {
      updatePersona(editingId, data);
    } else {
      createPersona(data);
    }
    setEditingId(null);
    setIsCreating(false);
    setForm(EMPTY_FORM);
  }, [form, editingId, createPersona, updatePersona]);

  const handleEdit = useCallback((persona: Persona) => {
    setEditingId(persona.id);
    setIsCreating(false);
    setForm(personaToForm(persona));
  }, []);

  const handleDelete = useCallback((id: string) => {
    deletePersona(id);
    if (editingId === id) {
      setEditingId(null);
      setForm(EMPTY_FORM);
    }
  }, [deletePersona, editingId]);

  const handleStartCreate = useCallback(() => {
    setIsCreating(true);
    setEditingId(null);
    setForm(EMPTY_FORM);
  }, []);

  const handleCancel = useCallback(() => {
    setIsCreating(false);
    setEditingId(null);
    setForm(EMPTY_FORM);
  }, []);

  const handleTest = useCallback(async () => {
    if (!testPrompt.trim() || !form.systemPrompt.trim()) return;
    setIsTesting(true);
    setTestResponse("");
    let accumulated = "";

    try {
      const systemB64 = btoa(unescape(encodeURIComponent(form.systemPrompt)));
      const handle = await execToolStreamInteractive(
        {
          bin: "picoclaw",
          args: [
            "chat",
            "--message", testPrompt.trim(),
            "--role", "developer",
            "--stream",
            "--no-history",
          ],
        },
        (data) => {
          const parsed = parseStreamBuffer(data + "\n");
          for (const chunk of parsed.chunks) {
            if (chunk.response) {
              accumulated += chunk.response;
              setTestResponse(accumulated);
            }
          }
        },
        (errLine) => {
          console.error("Persona test stderr:", errLine);
        },
      );
      testHandleRef.current = handle;
      await handle.done;
    } catch (err) {
      setTestResponse(`Erro: ${String(err)}`);
    } finally {
      setIsTesting(false);
      testHandleRef.current = null;
    }
  }, [testPrompt, form.systemPrompt]);

  const isEditing = isCreating || editingId !== null;

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">
          Crie personas customizadas com system prompts e parametros pre-definidos.
        </p>
        {!isEditing && (
          <Button size="sm" onClick={handleStartCreate}>
            <Plus className="h-3.5 w-3.5 mr-1" />
            Nova Persona
          </Button>
        )}
      </div>

      {/* Persona list */}
      {!isEditing && personas.length === 0 && (
        <Card>
          <CardContent className="py-8 text-center">
            <EmptyState icon="message" title="nenhuma persona criada ainda" className="py-0 pb-3" />
            <Button variant="outline" onClick={handleStartCreate}>
              <Plus className="h-3.5 w-3.5 mr-1" />
              Crie sua primeira persona
            </Button>
          </CardContent>
        </Card>
      )}

      {!isEditing && personas.length > 0 && (
        <div className="space-y-2">
          {personas.map((persona) => (
            <Card key={persona.id}>
              <CardContent className="py-3 px-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <h3 className="text-sm font-medium truncate">{persona.name}</h3>
                      {persona.params?.temperature && (
                        <Badge variant="outline" className="text-xs shrink-0">
                          temp {persona.params.temperature}
                        </Badge>
                      )}
                    </div>
                    {persona.description && (
                      <p className="text-xs text-muted-foreground mb-1.5">{persona.description}</p>
                    )}
                    <p className="text-xs text-muted-foreground/70 font-mono truncate">
                      {persona.systemPrompt}
                    </p>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7"
                      onClick={() => handleEdit(persona)}
                      title="Editar"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7 text-destructive/70 hover:text-destructive"
                      onClick={() => handleDelete(persona.id)}
                      title="Excluir"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Create / Edit form */}
      {isEditing && (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                {editingId ? "Editar Persona" : "Nova Persona"}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label className="text-xs">Nome</Label>
                  <Input
                    placeholder="Ex: Analista de Dados"
                    value={form.name}
                    onChange={(e) => setField("name", e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs">Descricao (opcional)</Label>
                  <Input
                    placeholder="Breve descricao do proposito"
                    value={form.description}
                    onChange={(e) => setField("description", e.target.value)}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <Label className="text-xs">System Prompt</Label>
                <Textarea
                  placeholder="Descreva a persona em detalhe. Ex: Voce e um especialista em..."
                  value={form.systemPrompt}
                  onChange={(e) => setField("systemPrompt", e.target.value)}
                  className="min-h-28 font-mono text-xs resize-y"
                />
              </div>

              <div className="space-y-2">
                <Label className="text-xs text-muted-foreground">Parametros (opcional — sobrescrevem o padrao)</Label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {([
                    { key: "temperature" as const, label: "Temperature", placeholder: "0.7" },
                    { key: "topK" as const, label: "Top-K", placeholder: "40" },
                    { key: "topP" as const, label: "Top-P", placeholder: "0.9" },
                    { key: "repeatPenalty" as const, label: "Repeat Penalty", placeholder: "1.1" },
                  ]).map(({ key, label, placeholder }) => (
                    <div key={key} className="space-y-1">
                      <Label className="text-xs text-muted-foreground">{label}</Label>
                      <Input
                        type="number"
                        step="0.05"
                        placeholder={placeholder}
                        value={form[key]}
                        onChange={(e) => setField(key, e.target.value)}
                        className="text-xs"
                      />
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Button
                  onClick={handleSave}
                  disabled={!form.name.trim() || !form.systemPrompt.trim()}
                >
                  {editingId ? "Salvar Alteracoes" : "Criar Persona"}
                </Button>
                <Button variant="outline" onClick={handleCancel}>
                  Cancelar
                </Button>
              </div>
            </CardContent>
          </Card>

          {/* Mini chat test */}
          <Card>
            <CardHeader>
              <CardTitle className="text-sm flex items-center gap-1.5">
                <MessageSquare className="h-3.5 w-3.5" />
                Testar Persona
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {!form.systemPrompt.trim() ? (
                <p className="text-xs text-muted-foreground">
                  Preencha o system prompt acima para testar.
                </p>
              ) : (
                <>
                  <div className="flex gap-2">
                    <Input
                      placeholder="Digite uma mensagem de teste..."
                      value={testPrompt}
                      onChange={(e) => setTestPrompt(e.target.value)}
                      className="text-xs"
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) {
                          e.preventDefault();
                          handleTest();
                        }
                      }}
                    />
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={isTesting || !testPrompt.trim()}
                      onClick={handleTest}
                    >
                      {isTesting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        "Testar"
                      )}
                    </Button>
                  </div>

                  {testResponse && (
                    <div className="rounded-none border border-border bg-muted/40 p-3 text-xs max-h-48 overflow-y-auto whitespace-pre-wrap">
                      {testResponse}
                    </div>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
