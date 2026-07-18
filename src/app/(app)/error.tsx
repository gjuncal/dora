"use client";

import { useEffect } from "react";

export default function AppError({
  error,
  unstable_retry,
}: {
  error: Error & { digest?: string };
  unstable_retry: () => void;
}) {
  useEffect(() => {
    console.error("App route error:", error);
  }, [error]);

  return (
    <div className="m-6 rounded-none border border-destructive/40 bg-destructive/5 p-4">
      <h2 className="text-base font-semibold text-destructive">Something went wrong in this route</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        The page failed to render. You can retry without reloading the whole app.
      </p>
      <button
        type="button"
        onClick={() => unstable_retry()}
        className="mt-3 rounded border border-destructive/40 px-3 py-1.5 text-sm text-destructive hover:bg-destructive/10"
      >
        Retry
      </button>
    </div>
  );
}
