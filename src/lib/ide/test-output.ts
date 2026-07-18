export type TestLineKind = "pass" | "fail" | "neutral";

/**
 * Classifies a single line of test-runner stdout/stderr for coloring in the tests panel.
 * "fail" checked first since e.g. pytest's summary line contains both "passed" and "failed".
 */
export function classifyTestLine(line: string): TestLineKind {
  if (/\bfail(ed|ure)?\b/i.test(line) || /\berror\b/i.test(line)) return "fail";
  if (/\bpass(ed)?\b/i.test(line) || /\bok\b/i.test(line)) return "pass";
  return "neutral";
}

export interface ClassifiedLine {
  text: string;
  kind: TestLineKind;
}

export function classifyTestOutput(output: string): ClassifiedLine[] {
  return output.split("\n").map((text) => ({ text, kind: classifyTestLine(text) }));
}
