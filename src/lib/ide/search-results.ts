export interface SearchMatch {
  file: string;
  line: number;
  text: string;
}

export interface GroupedSearchResult {
  file: string;
  matches: SearchMatch[];
}

/** Groups flat repo-search matches by file, preserving first-seen file order. */
export function groupSearchMatches(matches: SearchMatch[]): GroupedSearchResult[] {
  const order: string[] = [];
  const byFile = new Map<string, SearchMatch[]>();
  for (const match of matches) {
    if (!byFile.has(match.file)) {
      byFile.set(match.file, []);
      order.push(match.file);
    }
    byFile.get(match.file)!.push(match);
  }
  return order.map((file) => ({ file, matches: byFile.get(file)! }));
}
