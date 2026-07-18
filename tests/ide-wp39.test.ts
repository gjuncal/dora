import { describe, expect, it } from "vitest";
import { classifyTestLine, classifyTestOutput } from "@/lib/ide/test-output";
import { groupSearchMatches } from "@/lib/ide/search-results";
import { extractPatchTargets } from "@/lib/ide/patch-targets";
import { extractWrittenPaths, tabMatchesWrittenPaths, decideTabAction } from "@/lib/ide/agent-sync";
import { splitDiffByFile } from "@/lib/ide/git-diff";

describe("WP-39 classifyTestLine", () => {
  it("classifies a failure line", () => {
    expect(classifyTestLine("3 failed, 5 passed in 1.2s")).toBe("fail");
  });
  it("classifies a pure pass line", () => {
    expect(classifyTestLine("8 passed in 0.5s")).toBe("pass");
  });
  it("classifies an error line as fail", () => {
    expect(classifyTestLine("ERROR: connection refused")).toBe("fail");
  });
  it("classifies unrelated output as neutral", () => {
    expect(classifyTestLine("collecting tests...")).toBe("neutral");
  });
  it("classifyTestOutput splits and classifies every line", () => {
    const lines = classifyTestOutput("ok\nFAIL: test_x\npassed");
    expect(lines).toEqual([
      { text: "ok", kind: "pass" },
      { text: "FAIL: test_x", kind: "fail" },
      { text: "passed", kind: "pass" },
    ]);
  });
});

describe("WP-39 groupSearchMatches", () => {
  it("groups matches by file preserving first-seen order", () => {
    const grouped = groupSearchMatches([
      { file: "b.ts", line: 1, text: "x" },
      { file: "a.ts", line: 2, text: "y" },
      { file: "b.ts", line: 9, text: "z" },
    ]);
    expect(grouped.map((g) => g.file)).toEqual(["b.ts", "a.ts"]);
    expect(grouped[0].matches).toHaveLength(2);
    expect(grouped[1].matches).toHaveLength(1);
  });
  it("returns an empty array for no matches", () => {
    expect(groupSearchMatches([])).toEqual([]);
  });
});

describe("WP-39 extractPatchTargets", () => {
  it("extracts a single target path, stripping b/ prefix", () => {
    const patch = "--- a/foo.py\n+++ b/foo.py\n@@ -1 +1 @@\n-old\n+new\n";
    expect(extractPatchTargets(patch)).toEqual(["foo.py"]);
  });
  it("ignores /dev/null targets (file deletion)", () => {
    const patch = "--- a/gone.py\n+++ /dev/null\n";
    expect(extractPatchTargets(patch)).toEqual([]);
  });
  it("dedupes repeated targets across multiple hunks", () => {
    const patch = "+++ b/x.py\n@@ -1 +1 @@\n+++ b/x.py\n@@ -5 +5 @@\n";
    expect(extractPatchTargets(patch)).toEqual(["x.py"]);
  });
});

describe("WP-39 extractWrittenPaths", () => {
  it("resolves a relative file_write path against the workspace root", () => {
    expect(extractWrittenPaths("file_write", { path: "src/foo.ts" }, "C:/repo")).toEqual(["C:/repo/src/foo.ts"]);
  });
  it("keeps an absolute file_write path unresolved", () => {
    expect(extractWrittenPaths("file_write", { path: "C:/repo/src/foo.ts" }, "C:/repo")).toEqual([
      "C:/repo/src/foo.ts",
    ]);
  });
  it("extracts and resolves apply_patch targets", () => {
    const patch = "+++ b/src/foo.ts\n";
    expect(extractWrittenPaths("apply_patch", { patch }, "C:/repo")).toEqual(["C:/repo/src/foo.ts"]);
  });
  it("returns an empty array for unrelated actions", () => {
    expect(extractWrittenPaths("run_tests", {}, "C:/repo")).toEqual([]);
  });
});

describe("WP-39 tabMatchesWrittenPaths", () => {
  it("matches identical paths regardless of slash direction and case", () => {
    expect(tabMatchesWrittenPaths("C:\\repo\\src\\Foo.ts", ["c:/repo/src/foo.ts"])).toBe(true);
  });
  it("does not match an unrelated path", () => {
    expect(tabMatchesWrittenPaths("C:/repo/src/bar.ts", ["c:/repo/src/foo.ts"])).toBe(false);
  });
});

describe("WP-39 decideTabAction", () => {
  it("does nothing for a tab that isn't open", () => {
    expect(decideTabAction({ isOpen: false, isDirty: false })).toBe("none");
  });
  it("reloads a clean open tab", () => {
    expect(decideTabAction({ isOpen: true, isDirty: false })).toBe("reload");
  });
  it("flags a conflict for a dirty open tab", () => {
    expect(decideTabAction({ isOpen: true, isDirty: true })).toBe("conflict");
  });
});

describe("WP-39 splitDiffByFile", () => {
  const diff = [
    "diff --git a/foo.py b/foo.py",
    "index 111..222 100644",
    "--- a/foo.py",
    "+++ b/foo.py",
    "@@ -1 +1 @@",
    "-old",
    "+new",
    "diff --git a/bar.py b/bar.py",
    "--- a/bar.py",
    "+++ b/bar.py",
    "@@ -1 +1 @@",
    "-x",
    "+y",
  ].join("\n");

  it("splits a multi-file diff into per-file segments", () => {
    const segments = splitDiffByFile(diff);
    expect(Object.keys(segments)).toEqual(["foo.py", "bar.py"]);
    expect(segments["foo.py"]).toContain("-old");
    expect(segments["foo.py"]).not.toContain("-x");
    expect(segments["bar.py"]).toContain("-x");
  });

  it("returns an empty object for an empty diff", () => {
    expect(splitDiffByFile("")).toEqual({});
  });
});
