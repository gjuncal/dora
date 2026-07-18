/**
 * Skills CLI — manage agent skills (abilities) stored as YAML blocks
 * inside each agent's prompt file under agent/prompts/.
 *
 * Skill format in prompt markdown:
 *   <!-- skill:skill-id -->
 *   ## Skill Name
 *   description and instructions...
 *   <!-- /skill:skill-id -->
 */

import { execTool } from "./executor";

export interface Skill {
  id: string;
  name: string;
  description: string;
  agentRole: string;
  path?: string;
  source?: string;
}

export interface SkillFile {
  id: string;
  name: string;
  description: string;
  tools: string[];
}

// ─── Filesystem helpers (Tauri sidecar) ──────────────────────────

/**
 * List all skills for a given agent role by reading the prompt file.
 */
export async function listSkills(agentRole: string): Promise<Skill[]> {
  const result = await execTool<string>({
    bin: "picoclaw",
    args: ["skills", "list", "--role", agentRole, "--json"],
    parseJson: true,
  });

  if (result.success && result.data) {
    return (result.data as any) as Skill[];
  }

  return [];
}

/**
 * List draft skills proposed by the agent but not yet active.
 */
export async function listSkillDrafts(agentRole: string): Promise<Skill[]> {
  const result = await execTool<string>({
    bin: "picoclaw",
    args: ["skills", "drafts", "--role", agentRole, "--json"],
    parseJson: true,
  });

  if (result.success && result.data) {
    return (result.data as any) as Skill[];
  }

  return [];
}

/**
 * Create a new skill for an agent role.
 */
export async function createSkill(
  agentRole: string,
  name: string,
  description: string,
  tools: string[] = []
): Promise<{ success: boolean; error?: string }> {
  const result = await execTool({
    bin: "picoclaw",
    args: [
      "skills", "create",
      "--role", agentRole,
      "--name", name,
      "--description", description,
      ...(tools.length ? ["--tools", tools.join(",")] : []),
      "--json",
    ],
  });

  return { success: result.success, error: result.error ?? undefined };
}

/**
 * Delete a skill from an agent role.
 */
export async function deleteSkill(
  agentRole: string,
  skillId: string
): Promise<{ success: boolean; error?: string }> {
  const result = await execTool({
    bin: "picoclaw",
    args: ["skills", "delete", "--role", agentRole, "--id", skillId, "--json"],
  });

  return { success: result.success, error: result.error ?? undefined };
}

export async function promoteSkillDraft(
  agentRole: string,
  skillId: string
): Promise<{ success: boolean; error?: string }> {
  const result = await execTool<{ promoted?: boolean; status?: string; error?: string }>({
    bin: "picoclaw",
    args: ["skills", "promote", "--role", agentRole, "--id", skillId, "--json"],
  });

  const dataError = result.data?.error;
  return {
    success: result.success && result.data?.promoted === true,
    error: result.error ?? dataError ?? (result.data?.promoted ? undefined : result.data?.status),
  };
}

export async function rejectSkillDraft(
  agentRole: string,
  skillId: string
): Promise<{ success: boolean; error?: string }> {
  const result = await execTool<{ rejected?: boolean; status?: string; error?: string }>({
    bin: "picoclaw",
    args: ["skills", "reject", "--role", agentRole, "--id", skillId, "--json"],
  });

  const dataError = result.data?.error;
  return {
    success: result.success && result.data?.rejected === true,
    error: result.error ?? dataError ?? (result.data?.rejected ? undefined : result.data?.status),
  };
}
