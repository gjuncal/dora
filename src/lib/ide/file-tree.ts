/** Pure helpers for the IDE file tree (WP-38): ignore-list filtering and sort order. */

export interface IdeTreeEntry {
  name: string;
  isDirectory: boolean;
  isFile: boolean;
  isSymlink: boolean;
}

export const IDE_IGNORED_DIRS = [
  "node_modules",
  ".git",
  "__pycache__",
  "target",
  "out",
  ".next",
];

export function filterIgnored<T extends IdeTreeEntry>(entries: T[]): T[] {
  return entries.filter((entry) => !(entry.isDirectory && IDE_IGNORED_DIRS.includes(entry.name)));
}

/** Folders first, then files, both alphabetical (case-insensitive), matching a typical file explorer. */
export function sortTreeEntries<T extends IdeTreeEntry>(entries: T[]): T[] {
  return [...entries].sort((a, b) => {
    if (a.isDirectory !== b.isDirectory) return a.isDirectory ? -1 : 1;
    return a.name.localeCompare(b.name, undefined, { sensitivity: "base" });
  });
}
