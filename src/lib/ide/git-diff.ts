/**
 * Splits a full unified `git diff` output into per-file segments, keyed by the file path
 * as it appears in the `+++ b/<path>` header. Used by the git panel to show only the
 * hunk for whichever changed file the user clicked.
 */
export function splitDiffByFile(diff: string): Record<string, string> {
  const segments: Record<string, string> = {};
  const lines = diff.split("\n");
  let currentFile: string | null = null;
  let currentLines: string[] = [];

  const flush = () => {
    if (currentFile) segments[currentFile] = currentLines.join("\n");
  };

  for (const line of lines) {
    if (line.startsWith("diff --git ")) {
      flush();
      currentFile = null;
      currentLines = [line];
      continue;
    }
    currentLines.push(line);
    if (line.startsWith("+++ ")) {
      let path = line.slice(4).trim();
      if (path.startsWith("b/")) path = path.slice(2);
      if (path !== "/dev/null") currentFile = path;
    }
  }
  flush();
  return segments;
}
