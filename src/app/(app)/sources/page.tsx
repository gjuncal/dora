"use client";

import { useState } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { Download } from "@/components/ui/pixel-icon";
import { SearchBar } from "@/components/features/sources/search-bar";
import { PipelineStatus } from "@/components/features/sources/pipeline-status";
import { ReviewQueue } from "@/components/features/sources/review-queue";
import { SavedSearches } from "@/components/features/sources/saved-searches";
import { exportSources } from "@/lib/cli/sourceclaw";

export default function SourcesPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);

  const handleExportBib = async () => {
    const target = await save({
      defaultPath: "approved-sources.bib",
      filters: [{ name: "BibTeX", extensions: ["bib"] }],
    });
    if (!target) return;
    await exportSources("bib", target, { status: "approved" });
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Sources</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Discover, dedup and curate academic sources for the dissertation corpus
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={handleExportBib}>
          <Download className="h-4 w-4" /> Export approved .bib
        </Button>
      </div>

      <div className="space-y-4 border-2 border-border bg-card p-4 shadow-pixel-sm">
        <SearchBar onSearched={bump} />
        <PipelineStatus onRun={bump} />
      </div>

      <Tabs defaultValue="review">
        <TabsList>
          <TabsTrigger value="review">Review queue</TabsTrigger>
          <TabsTrigger value="saved">Saved searches</TabsTrigger>
        </TabsList>

        <TabsContent value="review" className="mt-4">
          <ReviewQueue refreshKey={refreshKey} />
        </TabsContent>

        <TabsContent value="saved" className="mt-4">
          <SavedSearches refreshKey={refreshKey} onRun={bump} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
