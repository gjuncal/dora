"use client";

import { useCallback, useState } from "react";
import type { ModelfileParams } from "@/lib/cli/finetune";

export interface Persona {
  id: string;
  name: string;
  description: string;
  systemPrompt: string;
  params?: Partial<ModelfileParams>;
  createdAt: number;
}

const STORAGE_KEY = "toneclaw-personas";

function loadPersonas(): Persona[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Persona[]) : [];
  } catch {
    return [];
  }
}

function savePersonas(personas: Persona[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(personas));
}

export function usePersonas() {
  const [personas, setPersonas] = useState<Persona[]>(loadPersonas);

  const createPersona = useCallback((data: Omit<Persona, "id" | "createdAt">) => {
    setPersonas((prev) => {
      const next = [
        ...prev,
        { ...data, id: crypto.randomUUID(), createdAt: Date.now() },
      ];
      savePersonas(next);
      return next;
    });
  }, []);

  const updatePersona = useCallback((id: string, data: Partial<Omit<Persona, "id" | "createdAt">>) => {
    setPersonas((prev) => {
      const next = prev.map((p) => (p.id === id ? { ...p, ...data } : p));
      savePersonas(next);
      return next;
    });
  }, []);

  const deletePersona = useCallback((id: string) => {
    setPersonas((prev) => {
      const next = prev.filter((p) => p.id !== id);
      savePersonas(next);
      return next;
    });
  }, []);

  return { personas, createPersona, updatePersona, deletePersona };
}
