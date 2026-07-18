"use client";

import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { AlertTriangle, Copy, Check } from "@/components/ui/pixel-icon";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
  copied: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null, copied: false };
  }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { hasError: true, error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[dora Error]", error, info.componentStack);
  }

  private handleCopy = async () => {
    const { error } = this.state;
    if (!error) return;
    const debugInfo = [
      `dora v0.1.0-beta`,
      `Error: ${error.message}`,
      `Stack: ${error.stack ?? "N/A"}`,
      `Time: ${new Date().toISOString()}`,
      `UserAgent: ${typeof navigator !== "undefined" ? navigator.userAgent : "N/A"}`,
    ].join("\n\n");

    try {
      await navigator.clipboard.writeText(debugInfo);
      this.setState({ copied: true });
      setTimeout(() => this.setState({ copied: false }), 2000);
    } catch {
      // Fallback: select text if clipboard API fails
    }
  };

  private handleReload = () => {
    this.setState({ hasError: false, error: null });
  };

  render() {
    if (!this.state.hasError) return this.props.children;

    const { error, copied } = this.state;

    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="w-full max-w-md space-y-4 rounded-none border border-destructive/30 bg-card p-6 shadow-[4px_4px_0_hsl(var(--destructive)/0.35)]">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-none border border-destructive/30 bg-destructive/10">
              <AlertTriangle className="h-5 w-5 text-destructive" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-foreground">
                Algo deu errado
              </h2>
              <p className="text-sm text-muted-foreground">
                Um erro inesperado ocorreu na aplicacao.
              </p>
            </div>
          </div>

          {error && (
            <pre className="max-h-32 overflow-auto rounded-none border border-border bg-muted p-3 font-mono text-xs text-muted-foreground">
              {error.message}
            </pre>
          )}

          <div className="flex gap-2">
            <button
              onClick={this.handleReload}
              className="flex-1 rounded-none bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 transition-none"
            >
              Tentar Novamente
            </button>
            <button
              onClick={this.handleCopy}
              className="flex items-center gap-1.5 rounded-none border border-border px-3 py-2 text-sm text-muted-foreground hover:bg-muted transition-none"
            >
              {copied ? (
                <Check className="h-3.5 w-3.5" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              {copied ? "Copiado" : "Copiar debug"}
            </button>
          </div>

          <p className="text-center text-xs text-muted-foreground">
            Envie as informacoes de debug para o desenvolvedor para ajudar a corrigir o problema.
          </p>
        </div>
      </div>
    );
  }
}
