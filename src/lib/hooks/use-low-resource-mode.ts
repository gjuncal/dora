"use client";

import { useEffect, useState } from "react";
import { getLowResourceMode, setLowResourceMode, LOW_RESOURCE_EVENT } from "@/lib/cli/low-resource";
import type { LowResourceStatus } from "@/lib/cli/low-resource";

export function useLowResourceMode() {
  const [enabled, setEnabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [toggling, setToggling] = useState(false);

  useEffect(() => {
    async function check() {
      try {
        const status = await getLowResourceMode();
        setEnabled(status.enabled);
      } catch (error) {
        // Sidecar unreachable: show the toggle as off rather than spinning forever.
        console.warn("useLowResourceMode: failed to read status", error);
        setEnabled(false);
      } finally {
        setLoading(false);
      }
    }
    check();

    function onFocus() {
      check();
    }
    function onChanged(event: Event) {
      const detail = (event as CustomEvent<LowResourceStatus>).detail;
      if (detail && typeof detail.enabled === "boolean") {
        setEnabled(detail.enabled);
      } else {
        check();
      }
    }
    window.addEventListener("focus", onFocus);
    window.addEventListener(LOW_RESOURCE_EVENT, onChanged);
    return () => {
      window.removeEventListener("focus", onFocus);
      window.removeEventListener(LOW_RESOURCE_EVENT, onChanged);
    };
  }, []);

  async function toggle() {
    setToggling(true);
    const next = !enabled;
    try {
      const status = await setLowResourceMode(next);
      setEnabled(status.enabled);
    } catch (error) {
      // Real state is unknown -- leave `enabled` as-is rather than guessing.
      console.warn("useLowResourceMode: failed to toggle", error);
    } finally {
      setToggling(false);
    }
  }

  return { enabled, loading, toggling, toggle };
}
