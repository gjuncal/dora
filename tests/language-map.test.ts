import { describe, expect, it } from "vitest";
import { languageForPath } from "@/lib/ide/language-map";

describe("WP-38 languageForPath", () => {
  it("maps python extensions", () => {
    expect(languageForPath("scripts/picoclaw.py")).toBe("python");
    expect(languageForPath("stub.pyi")).toBe("python");
  });

  it("maps javascript/typescript extensions", () => {
    expect(languageForPath("src/app.tsx")).toBe("javascript");
    expect(languageForPath("src/app.ts")).toBe("javascript");
    expect(languageForPath("index.js")).toBe("javascript");
    expect(languageForPath("index.jsx")).toBe("javascript");
    expect(languageForPath("build.mjs")).toBe("javascript");
    expect(languageForPath("build.cjs")).toBe("javascript");
  });

  it("maps json/yaml/markdown extensions", () => {
    expect(languageForPath("package.json")).toBe("json");
    expect(languageForPath("tsconfig.jsonc")).toBe("json");
    expect(languageForPath("docker-compose.yaml")).toBe("yaml");
    expect(languageForPath("docker-compose.yml")).toBe("yaml");
    expect(languageForPath("README.md")).toBe("markdown");
    expect(languageForPath("doc.mdx")).toBe("markdown");
  });

  it("is case-insensitive on the extension", () => {
    expect(languageForPath("Main.PY")).toBe("python");
  });

  it("falls back to text for unknown or missing extensions", () => {
    expect(languageForPath("Makefile")).toBe("text");
    expect(languageForPath("binary.exe")).toBe("text");
    expect(languageForPath("no-extension")).toBe("text");
  });

  it("does not treat a leading dot (dotfile) as an extension", () => {
    expect(languageForPath(".gitignore")).toBe("text");
  });

  it("handles both path separators", () => {
    expect(languageForPath("C:\\projetos\\toneclaw\\src\\app\\page.tsx")).toBe("javascript");
  });
});
