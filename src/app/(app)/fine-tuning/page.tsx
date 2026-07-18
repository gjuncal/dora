"use client";

import { useState } from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CustomizeTab } from "@/components/features/fine-tuning/customize-tab";
import { DatasetsTab } from "@/components/features/fine-tuning/datasets-tab";
import { TrainTab } from "@/components/features/fine-tuning/train-tab";
import { PersonasTab } from "@/components/features/fine-tuning/personas-tab";
import { FineTuningHelp } from "@/components/features/fine-tuning/fine-tuning-help";
import { useFinetune } from "@/lib/hooks/use-finetune";
import { usePersonas } from "@/lib/hooks/use-personas";

export default function FineTuningPage() {
  const [activeTab, setActiveTab] = useState("customize");
  const {
    models,
    modelsLoading,
    modelfileParams,
    customModelName,
    datasetRole,
    datasetPreview,
    datasetPreviewLoading,
    hardware,
    hardwareLoading,
    lastDatasetPath,
    lastDatasetEntries,
    refreshModels,
    setModelfileParam,
    setCustomModelName,
    setDatasetRole,
    setLastDatasetResult,
    refreshHardware,
  } = useFinetune();

  const { personas } = usePersonas();

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Fine-Tuning</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Customize e treine modelos locais com seus dados
          </p>
        </div>
        <FineTuningHelp onTabChange={setActiveTab} />
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList>
          <TabsTrigger value="customize">Customizar</TabsTrigger>
          <TabsTrigger value="personas">Personas</TabsTrigger>
          <TabsTrigger value="datasets">Datasets</TabsTrigger>
          <TabsTrigger value="train">Treinar</TabsTrigger>
        </TabsList>

        <TabsContent value="customize" className="mt-4">
          <CustomizeTab
            models={models}
            modelsLoading={modelsLoading}
            params={modelfileParams}
            customModelName={customModelName}
            onRefreshModels={refreshModels}
            onParamChange={setModelfileParam}
            onModelNameChange={setCustomModelName}
            userPersonas={personas}
          />
        </TabsContent>

        <TabsContent value="personas" className="mt-4">
          <PersonasTab />
        </TabsContent>

        <TabsContent value="datasets" className="mt-4">
          <DatasetsTab
            datasetRole={datasetRole}
            preview={datasetPreview}
            previewLoading={datasetPreviewLoading}
            onRoleChange={setDatasetRole}
            onDatasetGenerated={setLastDatasetResult}
          />
        </TabsContent>

        <TabsContent value="train" className="mt-4">
          <TrainTab
            hardware={hardware}
            hardwareLoading={hardwareLoading}
            onCheckHardware={refreshHardware}
            models={models}
            initialDatasetPath={lastDatasetPath}
            initialDatasetEntries={lastDatasetEntries}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
