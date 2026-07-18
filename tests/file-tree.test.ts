import { describe, expect, it } from "vitest";
import { IDE_IGNORED_DIRS, filterIgnored, sortTreeEntries, type IdeTreeEntry } from "@/lib/ide/file-tree";

function dir(name: string): IdeTreeEntry {
  return { name, isDirectory: true, isFile: false, isSymlink: false };
}

function file(name: string): IdeTreeEntry {
  return { name, isDirectory: false, isFile: true, isSymlink: false };
}

describe("WP-38 filterIgnored", () => {
  it("drops directories in the ignore list", () => {
    const entries = [dir("node_modules"), dir(".git"), dir("src"), file("package.json")];
    expect(filterIgnored(entries).map((e) => e.name)).toEqual(["src", "package.json"]);
  });

  it("does not drop a file whose name matches an ignored directory name", () => {
    const entries = [file("out"), dir("out")];
    expect(filterIgnored(entries).map((e) => e.name)).toEqual(["out"]);
    expect(filterIgnored(entries)[0].isFile).toBe(true);
  });

  it("covers every constant in IDE_IGNORED_DIRS", () => {
    const entries = IDE_IGNORED_DIRS.map(dir);
    expect(filterIgnored(entries)).toEqual([]);
  });
});

describe("WP-38 sortTreeEntries", () => {
  it("puts directories before files", () => {
    const entries = [file("b.ts"), dir("z-folder"), file("a.ts")];
    const sorted = sortTreeEntries(entries);
    expect(sorted.map((e) => e.name)).toEqual(["z-folder", "a.ts", "b.ts"]);
  });

  it("sorts alphabetically within each group, case-insensitively", () => {
    const entries = [dir("Beta"), dir("alpha"), file("Zeta.ts"), file("delta.ts")];
    const sorted = sortTreeEntries(entries);
    expect(sorted.map((e) => e.name)).toEqual(["alpha", "Beta", "delta.ts", "Zeta.ts"]);
  });

  it("does not mutate the input array", () => {
    const entries = [file("b.ts"), dir("a-folder")];
    const copy = [...entries];
    sortTreeEntries(entries);
    expect(entries).toEqual(copy);
  });
});
