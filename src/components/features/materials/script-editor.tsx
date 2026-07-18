"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Copy, Play } from "@/components/ui/pixel-icon";

interface ScriptEditorProps {
  title: string;
  language: "python" | "tcl";
  code: string;
  target: "VMD" | "SAMSON";
}

export function ScriptEditor({ title, language, code, target }: ScriptEditorProps) {
  const copyToClipboard = () => navigator.clipboard.writeText(code);

  return (
    <Card>
      <CardHeader className="pb-2 flex flex-row justify-between items-center">
        <CardTitle className="text-sm font-medium">{title}</CardTitle>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="text-xs">{target}</Badge>
          <Badge variant="secondary" className="text-xs">{language}</Badge>
          <Button variant="ghost" size="icon" className="h-6 w-6" onClick={copyToClipboard}>
            <Copy className="w-3 h-3" />
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        <pre className="bg-muted rounded-none p-3 overflow-x-auto text-xs font-mono text-foreground">
          <code>{code}</code>
        </pre>
      </CardContent>
    </Card>
  );
}
