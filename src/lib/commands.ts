/**
 * Slash-command registry for the chat composer (WP-40).
 *
 * Pure and framework-free so it can be unit-tested directly. The composer wires a
 * {@link CommandContext} (built from the chat context + router) and delegates every
 * `/command` to {@link handleComposerSubmit}. Unknown commands never reach the LLM.
 */

/** Role that every fresh conversation starts in (WP-28/WP-40 decision: always matue). */
export const INITIAL_ROLE = "matue" as const;

/**
 * Whether the dedicated IDE mode (WP-38) exists yet. While false, `/ide` and the
 * matue->developer chip degrade gracefully (switch to the developer persona instead
 * of navigating to a route that does not exist). WP-38 shipped the route, so this is
 * now true; `/ide` navigates for real and the chip's [abrir] button opens it.
 */
export const IDE_MODE_AVAILABLE = true;

/** Canonical agent role ids, plus friendly aliases accepted by `/role`. */
const ROLE_ALIASES: Record<string, string> = {
  matue: "matue",
  dev: "developer",
  developer: "developer",
  scientist: "material-scientist",
  material: "material-scientist",
  "material-scientist": "material-scientist",
  pm: "project-manager",
  manager: "project-manager",
  "project-manager": "project-manager",
};

export function resolveRole(name: string): string | null {
  return ROLE_ALIASES[name.trim().toLowerCase()] ?? null;
}

/** Side-effecting surface a command can drive. Mocked in tests. */
export interface CommandContext {
  setActiveRole: (role: string) => void;
  newChat: () => void;
  toggleMax: () => void;
  toggleWebSearch: () => void;
  toggleLowResource: () => void;
  navigate: (path: string) => void;
  sendMessage: (text: string, role: string) => void;
  focusInput: () => void;
  notify: (message: string) => void;
  /** True once WP-38 lands; controls `/ide` navigation vs. graceful degradation. */
  ideAvailable: boolean;
}

export interface CommandResult {
  /** Ask the composer to open the full command menu (only `/help`). */
  openMenu?: boolean;
}

export interface SlashCommand {
  name: string;
  description: string;
  argHint?: string;
  run: (ctx: CommandContext, args: string) => CommandResult | void;
}

export const COMMANDS: SlashCommand[] = [
  {
    name: "dev",
    description: "Ativa o persona developer (com mensagem, envia ja como developer)",
    argHint: "[mensagem]",
    run: (ctx, args) => {
      ctx.setActiveRole("developer");
      if (args) ctx.sendMessage(args, "developer");
      else ctx.focusInput();
    },
  },
  {
    name: "matue",
    description: "Volta para o persona matue (geral)",
    run: (ctx) => {
      ctx.setActiveRole("matue");
      ctx.focusInput();
    },
  },
  {
    name: "role",
    description: "Troca o persona ativo",
    argHint: "<matue|developer|material-scientist|project-manager>",
    run: (ctx, args) => {
      const role = resolveRole(args);
      if (!role) {
        ctx.notify(`role desconhecido: ${args || "(vazio)"} — use matue, developer, material-scientist ou project-manager`);
        return;
      }
      ctx.setActiveRole(role);
      ctx.focusInput();
    },
  },
  {
    name: "ide",
    description: "Abre o modo IDE (loop com o developer)",
    run: (ctx) => {
      if (ctx.ideAvailable) {
        ctx.navigate("/ide");
        return;
      }
      ctx.setActiveRole("developer");
      ctx.notify("modo IDE ainda nao disponivel — persona developer ativado");
      ctx.focusInput();
    },
  },
  {
    name: "eco",
    description: "Alterna o modo de baixo recurso (modelo pequeno)",
    run: (ctx) => ctx.toggleLowResource(),
  },
  {
    name: "new",
    description: "Nova conversa (volta para matue)",
    run: (ctx) => ctx.newChat(),
  },
  {
    name: "max",
    description: "Alterna o modo MAX (modelo em nuvem)",
    run: (ctx) => ctx.toggleMax(),
  },
  {
    name: "web",
    description: "Alterna a busca web (SearXNG)",
    run: (ctx) => ctx.toggleWebSearch(),
  },
  {
    name: "help",
    description: "Mostra todos os comandos disponiveis",
    run: () => ({ openMenu: true }),
  },
];

export function getCommand(name: string): SlashCommand | undefined {
  const lowered = name.trim().toLowerCase();
  return COMMANDS.find((c) => c.name === lowered);
}

/**
 * Parse a raw composer string into a command. Only recognizes `/` at position 0.
 * `//text` is an escape (returns null) so the user can send text starting with a
 * slash; a lone `/` or a `/` followed by whitespace is not a command either.
 */
export function parseSlashCommand(input: string): { name: string; args: string } | null {
  const match = /^\/([A-Za-z][\w-]*)(?:\s+([\s\S]*))?$/.exec(input);
  if (!match) return null;
  return { name: match[1].toLowerCase(), args: (match[2] ?? "").trim() };
}

/** `//foo` -> `/foo` (send text that begins with a slash); everything else unchanged. */
export function stripSlashEscape(input: string): string {
  return input.startsWith("//") ? input.slice(1) : input;
}

/** True when the command menu should be visible for the current composer value. */
export function shouldShowMenu(input: string): boolean {
  return /^\/[A-Za-z][\w-]*$/.test(input) || input === "/";
}

/** Commands to show in the menu for the current composer value (prefix, then substring). */
export function filterCommands(input: string): SlashCommand[] {
  const query = input.replace(/^\//, "").toLowerCase();
  if (!query) return [...COMMANDS];
  const byPrefix = COMMANDS.filter((c) => c.name.startsWith(query));
  if (byPrefix.length > 0) return byPrefix;
  return COMMANDS.filter((c) => c.name.includes(query));
}

export type SubmitOutcome =
  | { type: "command"; name: string; result: CommandResult }
  | { type: "unknown"; name: string }
  | { type: "send"; text: string };

/**
 * Decide what a composer submission means and run any matched command's side effects.
 * Returns `send` for plain text (with `//` escapes resolved), `command` when a known
 * command ran, or `unknown` for an unrecognized `/command` (never sent to the LLM).
 */
export function handleComposerSubmit(input: string, ctx: CommandContext): SubmitOutcome {
  const parsed = parseSlashCommand(input);
  if (!parsed) {
    return { type: "send", text: stripSlashEscape(input) };
  }
  const command = getCommand(parsed.name);
  if (!command) {
    return { type: "unknown", name: parsed.name };
  }
  const result = command.run(ctx, parsed.args) ?? {};
  return { type: "command", name: parsed.name, result };
}

/** Pure decision for the matue->developer "open IDE?" chip (WP-40 step 4). */
export function shouldSuggestIde(route: string | undefined, currentPath: string): boolean {
  return route === "developer" && currentPath !== "/ide";
}
