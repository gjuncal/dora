export type ToolActionSafety = "safe" | "needs_approval" | "blocked";
export type CodeAssistantMode = "manual" | "auto" | "review";
export type ArtifactType = "file" | "chart" | "table" | "diff" | "code";
export type ExternalProvider = "auto" | "codex" | "openrouter" | "gemini";
/** matue is the default/general persona (WP-28); the other three are delegation targets. */
export type AgentRole = "matue" | "material-scientist" | "developer" | "project-manager";

export interface Artifact {
  id: string;
  type: ArtifactType;
  title: string;
  sourceTool?: string;
  path?: string;
  content?: string;
  metadata?: Record<string, unknown>;
  createdAt: number;
  /** Lifecycle status of the artifact. Defaults to "ready" when absent. */
  status?: "ready" | "failed" | "pending";
  /** Human-readable error message when status === "failed". */
  error?: string;
}

export interface PendingToolApproval {
  id: string;
  action: string;
  params: Record<string, unknown>;
  reason?: string;
  agentRole: AgentRole;
  loopDepth: number;
  requestedAt: number;
  messageId?: string;
}

// === Chat ===
export interface Message {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  agentRole?: AgentRole;
  agentLayer?: "picoclaw" | "openclaw" | "codex" | "openrouter" | "gemini";  // which layer handled it
  timestamp: number;
  attachments?: Attachment[];
  artifacts?: Artifact[];
  isStreaming?: boolean;
  toolCall?: { action: string; params: Record<string, unknown> };
  toolResult?: string;
  isHidden?: boolean;
  toolApproval?: {
    id: string;
    status: "pending" | "approved" | "denied" | "blocked";
    action: string;
    params: Record<string, unknown>;
    reason?: string;
  };
  agentIterations?: number;
  agentTier?: number;
  agentModel?: string;
  modelProfile?: string;
  estimatedCostUsd?: number;
}

export interface Attachment {
  name: string;
  type: "file" | "image";
  url: string;                              // local blob URL or path
}

export interface ChatSession {
  id: string;
  title: string;
  role: string;
  createdAt: number;
  updatedAt: number;
}

export interface ChatState {
  messages: Message[];
  isLoading: boolean;
  activeRole: Message["agentRole"];
  isMax: boolean;               // MAX mode: routes to cloud provider
  isWebSearchEnabled: boolean;
  externalProvider: ExternalProvider;
  isOpenClawOnboarding?: boolean;
  assistantMode: CodeAssistantMode;
  error: string | null;
  currentSessionId: string | null;
  sessions: ChatSession[];
  pendingApprovals: PendingToolApproval[];
  /** WP-40: pending "matue delegated to developer — open IDE?" invitation, or null. */
  ideSuggestion?: { reason: string; at: number } | null;
  loopStatus?: {
    iteration: number;
    maxIterations: number;
    currentTool?: string;
    provider?: "picoclaw" | "codex" | "openrouter" | "gemini" | "cloud";
    external?: boolean;
    agentMode?: string;
    swarmPhase?: string;
    swarmAgent?: string;
  } | null;
  steering?: {
    readOnly: boolean;
    noShell: boolean;
  };
}

// === Tools ===
export interface ToolHealth {
  name: string;
  bin: string;
  installed: boolean;
  version?: string;
  status: "online" | "offline" | "warning" | "error";
  error?: string;
}

export interface IntegrationStatus {
  configured: boolean;
  reachable: boolean;
  message?: string;
  error?: string;
  source?: string;
}

// === Email (himalaya) ===
export interface Email {
  id: string;
  from: string;
  subject: string;
  date: string;
  preview: string;
  isRead: boolean;
  hasAttachments: boolean;
}

// === Tasks (vja / Vikunja) ===
export interface Task {
  id: number;
  title: string;
  description: string;
  done: boolean;
  priority: number;           // 0=unset, 1=low, 2=med, 3=high, 4=urgent
  dueDate?: string;
  projectId: number;
  labels: string[];
  bucketId?: number;          // for kanban lanes
}

export interface Project {
  id: number;
  title: string;
  description: string;
}

// === HPC (DPDispatcher) ===
export interface HPCJob {
  id: string;
  name: string;
  status: "queued" | "running" | "completed" | "failed" | "canceled";
  scheduler: "slurm" | "pbs" | string;
  submittedAt: string;
  progress?: number;           // 0-100
}

// === Calendar (gogcli) ===
export interface CalendarEvent {
  id: string;
  title: string;
  start: string;
  end: string;
  location?: string;
  description?: string;
}

// === RAG (MiniRAG) ===
export interface RAGResult {
  chunk: string;
  source: string;
  score: number;
}

// === Bibliographic matrix (bibmatrix, WP-17) ===
export type BibEntryType = "article" | "preprint" | "patent" | "other";
export type BibReadStatus = "a_ler" | "lendo" | "lido" | "descartado";

export interface BibEntry {
  id: string;
  citekey: string | null;
  doi: string | null;
  year: number | null;
  type: BibEntryType | null;
  title: string | null;
  authors: string | null;
  venue: string | null;
  pfas: string | null;
  material: string | null;
  funcionalizacao: string | null;
  metodo: string | null;
  software: string | null;
  nivel_teoria: string | null;
  solvente: string | null;
  ph: string | null;
  forca_ionica: string | null;
  energia: string | null;
  capacidade: string | null;
  cinetica: string | null;
  mecanismo: string | null;
  limitacoes: string | null;
  dados_disponiveis: string | null;
  relevancia: string | null;
  citacoes_chave: string | null;
  decisao_uso: string | null;
  status_leitura: BibReadStatus;
  source_id: string | null;
  created_at: number;
  updated_at: number;
}

export type BibEntryInput = Partial<Omit<BibEntry, "id" | "created_at" | "updated_at">>;

export interface BibEntryFilters {
  material?: string;
  pfas?: string;
  metodo?: string;
  type?: BibEntryType;
  status?: BibReadStatus;
  search?: string;
}

// === Academic source discovery (sourceclaw, WP-18) ===
export type SourceType =
  | "article"
  | "preprint"
  | "patent"
  | "news"
  | "report"
  | "standard"
  | "official_doc"
  | "dataset";

export type SourceStatus =
  | "discovered"
  | "queued"
  | "fetched"
  | "extracted"
  | "deduped"
  | "scored"
  | "in_review"
  | "approved"
  | "rejected"
  | "superseded"
  | "failed";

export interface SourceRecord {
  id: string;
  type: SourceType;
  title: string | null;
  title_norm: string | null;
  abstract: string | null;
  year: number | null;
  doi: string | null;
  url: string | null;
  url_canonical: string | null;
  patent_id: string | null;
  authors_json: string | null;
  venue: string | null;
  language: string | null;
  content_sha256: string | null;
  pdf_fingerprint: string | null;
  first_seen_at: number;
  updated_at: number;
  status: SourceStatus;
  trust_score: number | null;
  relevance_score: number | null;
  review_decision: string | null;
  review_note: string | null;
  raw_path: string | null;
  text_path: string | null;
  access_date: number | null;
  connector: string | null;
  license_note: string | null;
}

export interface SourceFilters {
  status?: SourceStatus;
  type?: SourceType;
  doi?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export interface SourceListResult {
  items: SourceRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface SavedSearch {
  id: string;
  query: string;
  connectors: string[];
  created_at: number;
  schedule: string | null;
  last_run_at: number | null;
}

export interface SourceSearchSummary {
  query: string;
  connectors: Record<string, { found?: number; error?: string }>;
  inserted: number;
  merged: number;
  queued: number;
  search_id: string;
}

export interface PatentSearchSummary {
  query: string;
  connectors: Record<string, { found?: number; error?: string }>;
  inserted: number;
  merged: number;
  advanced: number;
  dedup: { processed: number; marked_duplicate: number; preprint_links: number; near_dup_suggestions: number };
  score: { processed: number };
}

export interface SourceRunSummary {
  fetch: { fetched: number; blocked_robots: number; failed: number };
  extract: { extracted: number };
  dedup: { processed: number; marked_duplicate: number };
  score: { processed: number };
}

export interface FeedStatus {
  name: string;
  kind: "rss" | "page";
  url: string;
  enabled: boolean;
  last_run_at: number | null;
  last_item_at: number | null;
  last_new_items: number | null;
  last_error: string | null;
  silent: boolean;
}

export interface SourceStatusSummary {
  sources_by_status: Record<string, number>;
  queue_by_state: Record<string, number>;
  fts_available: boolean;
  version: string;
  feeds: FeedStatus[];
}

export interface FeedsRunSummary {
  feeds: Record<string, { inserted: number; skipped_existing: number; blocked: number; error: string | null }>;
  inserted: number;
  skipped_existing: number;
  blocked_off_allowlist: number;
  dedup: { processed: number; marked_duplicate: number; preprint_links: number; near_dup_suggestions: number };
  score: { processed: number };
}
