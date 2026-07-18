/**
 * Extracts the file paths touched by a unified diff, from its `+++ ` headers.
 * Mirrors `_extract_patch_targets` in scripts/picoclaw.py so the frontend can
 * decide which open tabs an `apply_patch` tool call affects without a round-trip.
 */
export function extractPatchTargets(patchText: string): string[] {
  const targets: string[] = [];
  for (const line of patchText.split("\n")) {
    if (!line.startsWith("+++ ")) continue;
    let path = line.slice(4).trim();
    if (path === "/dev/null") continue;
    if (path.startsWith("b/") || path.startsWith("a/")) path = path.slice(2);
    if (path) targets.push(path);
  }
  return [...new Set(targets)];
}
