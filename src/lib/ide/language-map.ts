/** Maps a file path to the CodeMirror language id used by `code-editor.tsx` (WP-38). */
export type IdeLanguage = "python" | "javascript" | "json" | "yaml" | "markdown" | "text";

const EXTENSION_MAP: Record<string, IdeLanguage> = {
  py: "python",
  pyi: "python",
  ts: "javascript",
  tsx: "javascript",
  js: "javascript",
  jsx: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  json: "json",
  jsonc: "json",
  yaml: "yaml",
  yml: "yaml",
  md: "markdown",
  mdx: "markdown",
};

export function languageForPath(path: string): IdeLanguage {
  const fileName = path.split(/[\\/]/).pop() ?? path;
  const dotIndex = fileName.lastIndexOf(".");
  if (dotIndex <= 0) return "text";
  const ext = fileName.slice(dotIndex + 1).toLowerCase();
  return EXTENSION_MAP[ext] ?? "text";
}
