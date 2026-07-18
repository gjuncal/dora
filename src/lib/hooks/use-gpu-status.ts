"use client";

import { useEffect, useRef, useState } from "react";
import { checkGpuAcceleration } from "@/lib/cli/ollama-manager";
import { checkHardware } from "@/lib/cli/finetune";

const POLL_MS = 30000;

export interface GpuStatusInfo {
  /** True once we've observed at least one loaded model. */
  checked: boolean;
  /** True if the currently loaded local model is running with GPU acceleration. */
  accelerated: boolean;
  /** True if a dedicated GPU exists on this machine (from hardware-check). */
  gpuPresent: boolean;
  /** True when a dedicated GPU exists but inference is running CPU-only -- likely a corrupted/degraded Ollama install. */
  mismatch: boolean;
}

/** Polls Ollama's loaded-model VRAM usage and compares it against detected hardware. */
export function useGpuStatus() {
  const [status, setStatus] = useState<GpuStatusInfo>({
    checked: false,
    accelerated: false,
    gpuPresent: false,
    mismatch: false,
  });
  const gpuPresentRef = useRef<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      if (gpuPresentRef.current === null) {
        try {
          const hw = await checkHardware();
          gpuPresentRef.current = hw.gpu?.detected ?? false;
        } catch {
          gpuPresentRef.current = false;
        }
      }

      const accel = await checkGpuAcceleration();
      if (cancelled) return;
      const gpuPresent = gpuPresentRef.current ?? false;
      setStatus({
        checked: accel.checked,
        accelerated: accel.accelerated,
        gpuPresent,
        mismatch: accel.checked && gpuPresent && !accel.accelerated,
      });
    }

    poll();
    const interval = window.setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  return status;
}
