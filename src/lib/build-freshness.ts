/**
 * WP-00B: compare the running picoclaw sidecar's build fingerprint (from `picoclaw status`,
 * computed by scripts/gen_build_info.py at build:sidecars time) against the fingerprint the
 * currently-loaded frontend was built against (NEXT_PUBLIC_SOURCE_SHA256, embedded at `next
 * build` time by the same script). A mismatch means the packaged exe is stale relative to the
 * source it should have been rebuilt from -- git is never part of this comparison (see
 * docs/PLANO_IMPLEMENTACAO_MELHORIAS_PERFORMANCE_MESTRADO.md section 0.2).
 */
export type BuildFreshness = "match" | "stale" | "unknown";

export function computeBuildFreshness(
  actualSourceSha256: string | undefined,
  expectedSourceSha256: string | undefined
): BuildFreshness {
  if (!actualSourceSha256 || actualSourceSha256 === "unknown" || !expectedSourceSha256) {
    return "unknown";
  }
  return actualSourceSha256 === expectedSourceSha256 ? "match" : "stale";
}
