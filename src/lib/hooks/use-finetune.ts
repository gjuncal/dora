"use client";

import { useCallback, useEffect, useState } from "react";
import {
  checkHardware,
  listOllamaModels,
  previewDataset,
  type DatasetPreview,
  type HardwareCheckResult,
  type ModelfileParams,
  type OllamaModel,
} from "@/lib/cli/finetune";

export interface FinetuneState {
  // Models
  models: OllamaModel[];
  modelsLoading: boolean;

  // Modelfile params
  modelfileParams: ModelfileParams;
  customModelName: string;

  // Dataset
  datasetRole: string;
  datasetPreview: DatasetPreview | null;
  datasetPreviewLoading: boolean;

  // Hardware
  hardware: HardwareCheckResult | null;
  hardwareLoading: boolean;

  // Dataset → Train bridge
  lastDatasetPath: string;
  lastDatasetEntries: number;
}

export const DEFAULT_PARAMS: ModelfileParams = {
  base: "",
  system: "",
  temperature: "1.0",
  topK: "64",
  topP: "0.95",
  repeatPenalty: "1.1",
  numCtx: "4096",
};

export function useFinetune() {
  const [state, setState] = useState<FinetuneState>({
    models: [],
    modelsLoading: false,
    modelfileParams: DEFAULT_PARAMS,
    customModelName: "",
    datasetRole: "",
    datasetPreview: null,
    datasetPreviewLoading: false,
    hardware: null,
    hardwareLoading: false,
    lastDatasetPath: "",
    lastDatasetEntries: 0,
  });

  const refreshModels = useCallback(async () => {
    setState((prev) => ({ ...prev, modelsLoading: true }));
    const models = await listOllamaModels();
    setState((prev) => ({
      ...prev,
      models,
      modelsLoading: false,
      modelfileParams: {
        ...prev.modelfileParams,
        base:
          prev.modelfileParams.base ||
          models.find((model) => model.name.toLowerCase() === "gemma4:e4b")?.name ||
          models[0]?.name ||
          "",
      },
    }));
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      void refreshModels();
    }, 0);
    return () => clearTimeout(timer);
  }, [refreshModels]);

  const setModelfileParam = useCallback(
    <K extends keyof ModelfileParams>(key: K, value: ModelfileParams[K]) => {
      setState((prev) => ({
        ...prev,
        modelfileParams: { ...prev.modelfileParams, [key]: value },
      }));
    },
    [],
  );

  const setCustomModelName = useCallback((name: string) => {
    setState((prev) => ({ ...prev, customModelName: name }));
  }, []);

  const setDatasetRole = useCallback(
    async (role: string) => {
      setState((prev) => ({ ...prev, datasetRole: role, datasetPreviewLoading: true }));
      const preview = await previewDataset(role || undefined);
      setState((prev) => ({ ...prev, datasetPreview: preview, datasetPreviewLoading: false }));
    },
    [],
  );

  const setLastDatasetResult = useCallback((path: string, entries = 0) => {
    setState((prev) => ({ ...prev, lastDatasetPath: path, lastDatasetEntries: entries }));
  }, []);

  const refreshHardware = useCallback(async () => {
    setState((prev) => ({ ...prev, hardwareLoading: true }));
    const hardware = await checkHardware();
    setState((prev) => ({ ...prev, hardware, hardwareLoading: false }));
  }, []);

  return {
    ...state,
    refreshModels,
    setModelfileParam,
    setCustomModelName,
    setDatasetRole,
    setLastDatasetResult,
    refreshHardware,
  };
}
