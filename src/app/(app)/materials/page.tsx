"use client";

import { useState, useEffect } from "react";
import { execTool } from "@/lib/cli/executor";
import { listJobs } from "@/lib/cli/dpdispatcher";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { HPCJobCard } from "@/components/features/materials/hpc-job-card";
import { RAGSearch } from "@/components/features/materials/rag-search";
import { ScriptEditor } from "@/components/features/materials/script-editor";
import { BibMatrix } from "@/components/features/materials/bib-matrix";
import type { HPCJob } from "@/lib/types";

export default function MaterialsPage() {
  const [jobs, setJobs] = useState<HPCJob[]>([]);

  useEffect(() => {
    listJobs().then((r) => setJobs(r || [])).catch(() => {});
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">Material Science</h1>
        <p className="text-sm text-muted-foreground mt-1">HPC jobs, literature search, simulation scripts</p>
      </div>

      <Tabs defaultValue="jobs">
        <TabsList>
          <TabsTrigger value="jobs">HPC Jobs</TabsTrigger>
          <TabsTrigger value="search">Literature</TabsTrigger>
          <TabsTrigger value="bibliography">Bibliography</TabsTrigger>
          <TabsTrigger value="scripts">Scripts</TabsTrigger>
        </TabsList>

        <TabsContent value="jobs" className="mt-4">
          {jobs.length === 0 ? (
            <p className="text-sm text-muted-foreground">No jobs submitted. DPDispatcher not detected.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {jobs.map(j => <HPCJobCard key={j.id} job={j} />)}
            </div>
          )}
        </TabsContent>

        <TabsContent value="search" className="mt-4">
          <RAGSearch />
        </TabsContent>

        <TabsContent value="bibliography" className="mt-4">
          <BibMatrix />
        </TabsContent>

        <TabsContent value="scripts" className="mt-4">
          <ScriptEditor
            title="Example VMD Script"
            language="tcl"
            target="VMD"
            code={'mol new structure.pdb\nmol addfile trajectory.dcd waitfor all\nanimate goto start'}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
