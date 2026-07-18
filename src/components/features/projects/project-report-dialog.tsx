"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { generateProjectReport } from "@/lib/cli/project-report";

interface ProjectReportDialogProps {
  projectId: number | null;
}

export function ProjectReportDialog({ projectId }: ProjectReportDialogProps) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleOpen(nextOpen: boolean) {
    setOpen(nextOpen);
    if (!nextOpen) return;
    setLoading(true);
    setError(null);
    const report = await generateProjectReport(projectId ? String(projectId) : undefined);
    setLoading(false);
    if (!report) {
      setError("Failed to generate report.");
      return;
    }
    setMarkdown(report.reportMarkdown);
  }

  return (
    <Dialog open={open} onOpenChange={handleOpen}>
      <DialogTrigger render={<Button size="sm" variant="outline" />}>Generate Report</DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Status report</DialogTitle>
          <DialogDescription>
            Aggregates real Vikunja tasks/projects and recent chat session activity. Every line
            cites a real task or session id.
          </DialogDescription>
        </DialogHeader>

        {loading && <p className="text-sm text-muted-foreground">Generating...</p>}
        {error && <p className="text-sm text-destructive">{error}</p>}
        {markdown && (
          <pre className="max-h-96 overflow-auto rounded border border-border/60 bg-background/60 p-3 text-xs whitespace-pre-wrap">
            {markdown}
          </pre>
        )}
      </DialogContent>
    </Dialog>
  );
}
