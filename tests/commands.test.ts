import { describe, expect, it, vi } from "vitest";
import {
  parseSlashCommand,
  stripSlashEscape,
  shouldShowMenu,
  filterCommands,
  handleComposerSubmit,
  shouldSuggestIde,
  resolveRole,
  getCommand,
  COMMANDS,
  INITIAL_ROLE,
  IDE_MODE_AVAILABLE,
  type CommandContext,
} from "@/lib/commands";

function makeCtx(overrides: Partial<CommandContext> = {}): CommandContext {
  return {
    setActiveRole: vi.fn(),
    newChat: vi.fn(),
    toggleMax: vi.fn(),
    toggleWebSearch: vi.fn(),
    toggleLowResource: vi.fn(),
    navigate: vi.fn(),
    sendMessage: vi.fn(),
    focusInput: vi.fn(),
    notify: vi.fn(),
    ideAvailable: false,
    ...overrides,
  };
}

describe("parseSlashCommand", () => {
  it("parses a bare command", () => {
    expect(parseSlashCommand("/dev")).toEqual({ name: "dev", args: "" });
  });

  it("parses a command with arguments", () => {
    expect(parseSlashCommand("/dev conserte o bug X")).toEqual({ name: "dev", args: "conserte o bug X" });
  });

  it("lowercases the command name", () => {
    expect(parseSlashCommand("/DEV")).toEqual({ name: "dev", args: "" });
  });

  it("treats // as an escape, not a command", () => {
    expect(parseSlashCommand("//nao-e-comando")).toBeNull();
  });

  it("returns null for a lone slash", () => {
    expect(parseSlashCommand("/")).toBeNull();
  });

  it("returns null for a slash followed by whitespace", () => {
    expect(parseSlashCommand("/ hello")).toBeNull();
  });

  it("returns null for the empty string", () => {
    expect(parseSlashCommand("")).toBeNull();
  });

  it("returns null for plain text", () => {
    expect(parseSlashCommand("hello world")).toBeNull();
  });

  it("recognizes an unknown command name", () => {
    expect(parseSlashCommand("/desconhecido")).toEqual({ name: "desconhecido", args: "" });
  });
});

describe("stripSlashEscape", () => {
  it("removes one leading slash from an escape", () => {
    expect(stripSlashEscape("//nao-e-comando")).toBe("/nao-e-comando");
  });

  it("leaves normal text untouched", () => {
    expect(stripSlashEscape("hello")).toBe("hello");
  });
});

describe("shouldShowMenu / filterCommands", () => {
  it("shows the menu for a lone slash and lists everything", () => {
    expect(shouldShowMenu("/")).toBe(true);
    expect(filterCommands("/")).toHaveLength(COMMANDS.length);
  });

  it("filters by prefix as the user types", () => {
    expect(shouldShowMenu("/de")).toBe(true);
    expect(filterCommands("/de").map((c) => c.name)).toEqual(["dev"]);
  });

  it("closes the menu once a space (arguments) is typed", () => {
    expect(shouldShowMenu("/dev ")).toBe(false);
  });

  it("never shows the menu for an escape", () => {
    expect(shouldShowMenu("//x")).toBe(false);
  });
});

describe("resolveRole", () => {
  it("resolves canonical ids and aliases", () => {
    expect(resolveRole("dev")).toBe("developer");
    expect(resolveRole("developer")).toBe("developer");
    expect(resolveRole("pm")).toBe("project-manager");
    expect(resolveRole("scientist")).toBe("material-scientist");
    expect(resolveRole("matue")).toBe("matue");
  });

  it("returns null for an unknown role", () => {
    expect(resolveRole("wizard")).toBeNull();
  });
});

describe("command registry — each command drives the right context method", () => {
  it("exposes exactly the 9 documented commands", () => {
    expect(COMMANDS.map((c) => c.name).sort()).toEqual(
      ["dev", "eco", "help", "ide", "matue", "max", "new", "role", "web"].sort()
    );
  });

  it("/dev with args switches role AND sends as developer in one action", () => {
    const ctx = makeCtx();
    getCommand("dev")!.run(ctx, "conserte o bug X");
    expect(ctx.setActiveRole).toHaveBeenCalledWith("developer");
    expect(ctx.sendMessage).toHaveBeenCalledWith("conserte o bug X", "developer");
  });

  it("/dev without args only switches role and focuses the input", () => {
    const ctx = makeCtx();
    getCommand("dev")!.run(ctx, "");
    expect(ctx.setActiveRole).toHaveBeenCalledWith("developer");
    expect(ctx.sendMessage).not.toHaveBeenCalled();
    expect(ctx.focusInput).toHaveBeenCalled();
  });

  it("/matue returns to the matue persona", () => {
    const ctx = makeCtx();
    getCommand("matue")!.run(ctx, "");
    expect(ctx.setActiveRole).toHaveBeenCalledWith("matue");
  });

  it("/role sets a valid role and warns on an invalid one", () => {
    const ok = makeCtx();
    getCommand("role")!.run(ok, "pm");
    expect(ok.setActiveRole).toHaveBeenCalledWith("project-manager");

    const bad = makeCtx();
    getCommand("role")!.run(bad, "wizard");
    expect(bad.setActiveRole).not.toHaveBeenCalled();
    expect(bad.notify).toHaveBeenCalled();
  });

  it("/ide degrades to developer when IDE mode is unavailable", () => {
    const ctx = makeCtx({ ideAvailable: false });
    getCommand("ide")!.run(ctx, "");
    expect(ctx.navigate).not.toHaveBeenCalled();
    expect(ctx.setActiveRole).toHaveBeenCalledWith("developer");
    expect(ctx.notify).toHaveBeenCalled();
  });

  it("/ide navigates when IDE mode is available", () => {
    const ctx = makeCtx({ ideAvailable: true });
    getCommand("ide")!.run(ctx, "");
    expect(ctx.navigate).toHaveBeenCalledWith("/ide");
  });

  it("/eco toggles low-resource mode", () => {
    const ctx = makeCtx();
    getCommand("eco")!.run(ctx, "");
    expect(ctx.toggleLowResource).toHaveBeenCalled();
  });

  it("/new starts a new conversation", () => {
    const ctx = makeCtx();
    getCommand("new")!.run(ctx, "");
    expect(ctx.newChat).toHaveBeenCalled();
  });

  it("/max and /web toggle their modes", () => {
    const ctx = makeCtx();
    getCommand("max")!.run(ctx, "");
    getCommand("web")!.run(ctx, "");
    expect(ctx.toggleMax).toHaveBeenCalled();
    expect(ctx.toggleWebSearch).toHaveBeenCalled();
  });

  it("/help asks the composer to open the menu", () => {
    const ctx = makeCtx();
    expect(getCommand("help")!.run(ctx, "")).toEqual({ openMenu: true });
  });
});

describe("handleComposerSubmit", () => {
  it("sends plain text as a normal message", () => {
    const ctx = makeCtx();
    expect(handleComposerSubmit("ola dora", ctx)).toEqual({ type: "send", text: "ola dora" });
  });

  it("sends // escapes as text starting with a single slash", () => {
    const ctx = makeCtx();
    expect(handleComposerSubmit("//nao-e-comando", ctx)).toEqual({
      type: "send",
      text: "/nao-e-comando",
    });
  });

  it("runs a known command and never returns it as text", () => {
    const ctx = makeCtx();
    const outcome = handleComposerSubmit("/max", ctx);
    expect(outcome.type).toBe("command");
    expect(ctx.toggleMax).toHaveBeenCalled();
  });

  it("flags an unknown command without sending it", () => {
    const ctx = makeCtx();
    expect(handleComposerSubmit("/foobar", ctx)).toEqual({ type: "unknown", name: "foobar" });
    expect(ctx.sendMessage).not.toHaveBeenCalled();
  });
});

describe("shouldSuggestIde", () => {
  it("suggests when routed to developer outside /ide", () => {
    expect(shouldSuggestIde("developer", "/chat")).toBe(true);
  });

  it("does not suggest for other routes", () => {
    expect(shouldSuggestIde("material-scientist", "/chat")).toBe(false);
    expect(shouldSuggestIde(undefined, "/chat")).toBe(false);
  });

  it("never suggests when already inside /ide", () => {
    expect(shouldSuggestIde("developer", "/ide")).toBe(false);
  });
});

describe("WP-40 invariants", () => {
  it("every conversation starts in matue", () => {
    expect(INITIAL_ROLE).toBe("matue");
  });

  it("IDE mode is available now that WP-38 shipped", () => {
    expect(IDE_MODE_AVAILABLE).toBe(true);
  });
});
