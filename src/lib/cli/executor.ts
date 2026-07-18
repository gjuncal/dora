import { Command } from "@tauri-apps/plugin-shell";
import { resourceDir } from "@tauri-apps/api/path";

// WP-32: in the installed app, sidecars need to be told where `agent/` lives -- the
// bundled resources dir (see tauri.conf.json bundle.resources). In dev, resourceDir()
// points at src-tauri/target/..., not the repo root, so leave TONECLAW_ROOT unset and
// let picoclaw's own dev-mode root resolution (relative to scripts/picoclaw.py) apply.
let sidecarEnvPromise: Promise<Record<string, string> | undefined> | null = null;

function getSidecarEnv(): Promise<Record<string, string> | undefined> {
  if (process.env.NODE_ENV !== "production") {
    return Promise.resolve(undefined);
  }
  if (!sidecarEnvPromise) {
    sidecarEnvPromise = resourceDir()
      .then((dir) => ({ TONECLAW_ROOT: dir }))
      .catch(() => undefined);
  }
  return sidecarEnvPromise;
}

export interface ExecResult<T = unknown> {
  success: boolean;
  data: T | null;
  raw: string;
  error: string | null;
}

// Dev-only spawn counter for perf baseline metric #12/#13 (subprocess spawns per navigation).
let spawnCount = 0;

function recordSpawn(bin: string, args: string[]): void {
  spawnCount += 1;
  if (process.env.NODE_ENV !== "production") {
    console.debug(`[executor] spawn #${spawnCount}: ${bin} ${args.join(" ")}`);
  }
}

export function getSpawnCount(): number {
  return spawnCount;
}

export function resetSpawnCount(): void {
  spawnCount = 0;
}

interface ExecOptions {
  /** Must match a key registered in tauri.conf.json bundle.externalBin (without suffix) */
  bin: string;
  args: string[];
  parseJson?: boolean;
}

/**
 * Executes a registered Tauri sidecar binary.
 * `bin` must exactly match the name in tauri.conf.json externalBin (e.g. "picoclaw").
 */
export async function execTool<T = unknown>(options: ExecOptions): Promise<ExecResult<T>> {
  const { bin, args, parseJson = true } = options;

  try {
    recordSpawn(bin, args);
    const env = await getSidecarEnv();
    const command = env ? Command.sidecar(`binaries/${bin}`, args, { env }) : Command.sidecar(`binaries/${bin}`, args);
    const output = await command.execute();

    if (output.code !== 0) {
      const errDetail = `Exit: ${output.code} | stderr: ${output.stderr} | stdout: ${output.stdout}`;
      return { success: false, data: null, raw: errDetail, error: errDetail };
    }

    const stdout = output.stdout;

    if (parseJson) {
      try {
        const data = JSON.parse(stdout) as T;
        return { success: true, data, raw: stdout, error: null };
      } catch {
        return { success: true, data: null, raw: stdout, error: "Failed to parse JSON" };
      }
    }

    return { success: true, data: stdout as unknown as T, raw: stdout, error: null };
  } catch (err: any) {
    return { success: false, data: null, raw: "", error: String(err) };
  }
}

/**
 * Check if a sidecar binary is reachable.
 * Uses Command.sidecar with --version flag.
 */
export async function checkBinary(bin: string): Promise<{ installed: boolean; version?: string }> {
  try {
    recordSpawn(bin, ["--version"]);
    const env = await getSidecarEnv();
    const cmd = env
      ? Command.sidecar(`binaries/${bin}`, ["--version"], { env })
      : Command.sidecar(`binaries/${bin}`, ["--version"]);
    const out = await cmd.execute();
    if (out.code === 0) {
      return { installed: true, version: out.stdout.trim().split("\n")[0] };
    }
    return { installed: false };
  } catch {
    return { installed: false };
  }
}

/**
 * Handle for an interactive sidecar process that supports stdin writes and process kill.
 * Returned by execToolStreamInteractive().
 */
export interface ExecStreamHandle {
  /** Write a line to the process stdin (appends newline automatically). */
  write: (data: string) => Promise<void>;
  /** Kill the process immediately. */
  kill: () => Promise<void>;
  /** Resolves when the process exits. */
  done: Promise<ExecResult<string>>;
}

/**
 * Launches a sidecar process and streams stdout, while also exposing stdin writes
 * and a kill() method. Used for the agentic loop approval protocol (Etapa B).
 */
export async function execToolStreamInteractive(
  options: ExecOptions,
  onData: (data: string) => void,
  onError: (error: string) => void
): Promise<ExecStreamHandle> {
  const { bin, args } = options;
  recordSpawn(bin, args);
  const env = await getSidecarEnv();
  const command = env ? Command.sidecar(`binaries/${bin}`, args, { env }) : Command.sidecar(`binaries/${bin}`, args);
  let fullOutput = "";
  let fullStderr = "";

  let resolveDone!: (r: ExecResult<string>) => void;
  const done = new Promise<ExecResult<string>>((res) => { resolveDone = res; });

  command.stdout.on("data", (line) => {
    fullOutput += line + "\n";
    onData(line);
  });

  command.stderr.on("data", (line) => {
    fullStderr += line + "\n";
    onError(line);
  });

  command.on("error", (err) => {
    resolveDone({ success: false, data: null, raw: "", error: String(err) });
  });

  command.on("close", (data) => {
    if (data.code !== 0) {
      const errDetail = `Exit: ${data.code} | stderr: ${fullStderr} | stdout: ${fullOutput}`;
      resolveDone({ success: false, data: null, raw: errDetail, error: errDetail });
    } else {
      resolveDone({ success: true, data: fullOutput, raw: fullOutput, error: null });
    }
  });

  const child = await command.spawn();

  return {
    write: async (data: string) => {
      await child.write(data.endsWith("\n") ? data : data + "\n");
    },
    kill: async () => {
      await child.kill();
    },
    done,
  };
}

/**
 * Executes a registered Tauri sidecar binary and streams the stdout.
 */
export async function execToolStream(
  options: ExecOptions,
  onData: (data: string) => void,
  onError: (error: string) => void
): Promise<ExecResult<string>> {
  const { bin, args } = options;

  return new Promise(async (resolve) => {
    try {
      recordSpawn(bin, args);
      const env = await getSidecarEnv();
      const command = env
        ? Command.sidecar(`binaries/${bin}`, args, { env })
        : Command.sidecar(`binaries/${bin}`, args);
      let fullOutput = "";
      let fullStderr = "";

      command.stdout.on('data', (line) => {
        fullOutput += line + "\n";
        onData(line);
      });

      command.stderr.on('data', (line) => {
        fullStderr += line + "\n";
        onError(line);
      });

      command.on('error', (err) => {
        resolve({ success: false, data: null, raw: "", error: String(err) });
      });

      command.on('close', (data) => {
        if (data.code !== 0) {
          const errDetail = `Exit: ${data.code} | stderr: ${fullStderr} | stdout: ${fullOutput}`;
          resolve({ success: false, data: null, raw: errDetail, error: errDetail });
        } else {
          resolve({ success: true, data: fullOutput, raw: fullOutput, error: null });
        }
      });

      await command.spawn();
    } catch (err: any) {
      resolve({ success: false, data: null, raw: "", error: String(err) });
    }
  });
}

export async function execExcelCreate(
  filePath: string,
  rows: unknown[][],
  sheet?: string,
  sheets?: Array<{ name: string; rows: unknown[][] }>
): Promise<{ created: boolean; path: string; rows: number; sheet?: string; sheets?: string[] } | { error: string }> {
  let args: string[];
  if (sheets && sheets.length > 0) {
    const sheetsB64 = btoa(unescape(encodeURIComponent(JSON.stringify(sheets))));
    args = ["excel-create", "--path", filePath, "--sheets-b64", sheetsB64];
  } else {
    const rowsB64 = btoa(unescape(encodeURIComponent(JSON.stringify(rows))));
    args = ["excel-create", "--path", filePath, "--rows-b64", rowsB64, "--sheet", sheet ?? "Sheet1"];
  }
  const result = await execTool<{ created: boolean; path: string; rows: number; sheet?: string; sheets?: string[] }>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "excel-create failed" };
  return result.data;
}

export async function execWordCreate(
  filePath: string,
  content: string
): Promise<{ created: boolean; path: string } | { error: string }> {
  const contentB64 = btoa(unescape(encodeURIComponent(content)));
  const result = await execTool<{ created: boolean; path: string }>({
    bin: "picoclaw",
    args: ["word-create", "--path", filePath, "--content-b64", contentB64],
    parseJson: true,
  });
  if (!result.success || !result.data) return { error: result.error ?? "word-create failed" };
  return result.data;
}

export async function execFileRead(
  filePath: string
): Promise<{ content: string; size: number; path: string } | { error: string }> {
  const result = await execTool<{ content: string; size: number; path: string }>({
    bin: "picoclaw",
    args: ["file-read", "--path", filePath],
    parseJson: true,
  });
  if (!result.success || !result.data) {
    return { error: result.error ?? "file-read failed" };
  }
  return result.data;
}

export async function execFileWrite(
  filePath: string,
  content: string
): Promise<{ written: boolean; path: string } | { error: string }> {
  const result = await execTool<{ written: boolean; path: string }>({
    bin: "picoclaw",
    args: ["file-write", "--path", filePath, "--content", content],
    parseJson: true,
  });
  if (!result.success || !result.data) {
    return { error: result.error ?? "file-write failed" };
  }
  return result.data;
}

export async function execShell(
  command: string,
  cwd?: string,
  timeout = 30
): Promise<{ stdout: string; stderr: string; exit_code: number } | { error: string }> {
  const args = ["shell", "--command", command, "--timeout", String(timeout)];
  if (cwd) args.push("--cwd", cwd);
  const result = await execTool<{ stdout: string; stderr: string; exit_code: number }>({
    bin: "picoclaw",
    args,
    parseJson: true,
  });
  if (!result.success || !result.data) {
    return { error: result.error ?? "shell failed" };
  }
  return result.data;
}
