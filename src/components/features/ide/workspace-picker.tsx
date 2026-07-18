"use client";

import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { Button } from "@/components/ui/button";
import { Folder } from "@/components/ui/pixel-icon";

interface WorkspacePickerProps {
  onPick: (path: string) => void;
}

export function WorkspacePicker({ onPick }: WorkspacePickerProps) {
  const [error, setError] = useState<string | null>(null);

  const pick = async () => {
    setError(null);
    try {
      const selected = await open({ directory: true, title: "Escolher pasta do projeto" });
      if (typeof selected === "string") onPick(selected);
    } catch {
      setError("Nao foi possivel abrir o seletor de pasta.");
    }
  };

  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 border-2 border-border bg-card p-8 text-center">
      <div className="flex h-16 w-16 items-center justify-center border-2 border-primary bg-background shadow-pixel">
        <Folder className="h-8 w-8 text-primary" />
      </div>
      <h2 className="text-lg font-bold tracking-tight text-foreground">Modo IDE</h2>
      <p className="max-w-sm text-sm text-muted-foreground">
        Escolha a pasta do projeto para navegar os arquivos e editar com o copiloto developer ancorado.
      </p>
      <Button onClick={pick}>
        <Folder className="h-4 w-4" />
        Escolher pasta do projeto
      </Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}
