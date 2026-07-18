import type { DoraJob } from "./contracts";

export function buildPicoclawChatArgs(job: DoraJob, options: { stream?: boolean } = {}): string[] {
  const stream = options.stream ?? true;
  const args = ["chat", "--message", job.input, "--role", job.role];
  if (stream) args.push("--stream");

  const sessionId = job.metadata.sessionId ?? job.metadata.session_id;
  if (typeof sessionId === "string" && sessionId.trim()) {
    args.push("--session-id", sessionId);
  }

  if (job.metadata.maxMode || job.metadata.max_mode) {
    args.push("--max");
    const provider = job.metadata.maxProvider ?? job.metadata.max_provider;
    if (typeof provider === "string" && provider.trim() && provider !== "auto") {
      args.push("--max-provider", provider);
    }
  }

  const modelProfile = job.metadata.modelProfile ?? job.metadata.model_profile;
  if (typeof modelProfile === "string" && modelProfile.trim()) {
    args.push("--model-profile", modelProfile);
  }

  if (job.metadata.noHistory || job.metadata.no_history) {
    args.push("--no-history");
  }

  return args;
}
