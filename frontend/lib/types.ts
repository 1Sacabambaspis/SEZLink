export type ReadinessStatus =
  | "verified"
  | "declared"
  | "needs_verification"
  | "missing"
  | "absent"
  | "not_applicable";

export type MatchOutcome =
  | "met"
  | "declared"
  | "needs_verification"
  | "gap"
  | "unknown"
  | "manual_review"
  | "not_applicable";

export interface UserSummary {
  id: number;
  email: string;
  name: string;
  role: "owner" | "admin" | "viewer";
  sme_id: number | null;
  is_demo: boolean;
}

export interface SMESummary {
  id: number;
  code: string;
  company_name: string;
  registration_number: string | null;
  sector: string;
  business_description: string | null;
  district: string;
  district_name: string;
  year_established: number | null;
  employee_count: number | null;
  capacity_value: number | null;
  capacity_unit: string | null;
  product_family: string | null;
  unit_cost: number | null;
  is_demo: boolean;
}

/** Where a fact came from. Kept apart from whether it is verified: a scanned read is not a confirmation. */
export type Origin = "owner_declared" | "document_confirmed" | "retrieval_confirmed" | "owner_upload" | "demo_seed";

/** Exactly where something sits in its source file. */
export interface Locator {
  kind?: "pdf" | "image" | "xlsx" | "docx";
  page?: number | null;
  paragraph?: number;
  paragraphs?: number[];
  sheet?: string;
  row?: number;
  cells?: string;
  table?: number;
  /** Boxes given by a reading service, in its own page units (used only when one is connected). */
  polygons?: number[][];
  /** Box of a passage in PDF points, from the file's own text layer. */
  bbox?: [number, number, number, number];
  azure_size?: [number, number, string] | null;
}

export interface EvidenceRef {
  id?: number;
  document_id?: number;
  document_name?: string | null;
  page?: number | null;
  text?: string | null;
  status?: string;
  locator?: Locator | null;
  origin?: Origin | null;
  origin_label?: string | null;
  verification_date?: string | null;
  verified_by?: string | null;
  note?: string | null;
}

export interface CriterionResult {
  code: string;
  dimension: string;
  name: string;
  description: string;
  evidence_hint?: string;
  kind?: string;
  claimable?: boolean;
  recommendation?: string;
  status: ReadinessStatus;
  status_label: string;
  reason?: string;
  claimed_without_document?: boolean;
  points_possible: number;
  demonstrated: number;
  declared: number;
  unscored: number;
  evidence?: EvidenceRef[];
  evidence_document?: string | null;
  evidence_page?: number | null;
}

export interface DimensionResult {
  key: string;
  name: string;
  weight: number;
  applicable: number;
  demonstrated: number;
  declared: number;
  unscored: number;
  reported: number;
  claimed: number;
  plain_status?: string;
  counts: Record<ReadinessStatus, number>;
  criteria: CriterionResult[];
}

export interface ReadinessFinding {
  criterion_code: string;
  criterion_name: string;
  dimension: string;
  status: ReadinessStatus;
  status_label: string;
  points: number;
  action: string;
  recommendation: string;
  reason: string;
}

export interface ReadinessPayload {
  rubric_version?: string;
  computed_on?: string;
  plain_summary?: string;
  /** How the points are worked out, in words, with the weight given to a self-declared requirement. */
  rules?: { declared_credit: number; weights: Record<string, number>; text: string };
  scores: {
    demonstrated: number;
    declared: number;
    reported: number;
    claimed: number;
    unscored: number;
    evidence_completeness: number;
    applicable_criteria: number;
    counts: Record<ReadinessStatus, number>;
  };
  band: { name: string; min: number; max: number };
  next_band?: { name: string; min: number; points_to: number } | null;
  dimensions: DimensionResult[];
  criteria: CriterionResult[];
  findings: ReadinessFinding[];
}

export interface OpportunitySummary {
  id: number;
  code: string;
  title: string;
  industry: string;
  description: string | null;
  opportunity_type: string;
  location: string;
  district_name: string;
  buyer_type: string | null;
  required_capacity: number | null;
  capacity_unit: string | null;
  required_by: string | null;
  status: string;
  source_document_id: number | null;
  is_demo: boolean;
  requirement_count: number;
  match?: {
    fit: number;
    mandatory_met: number;
    mandatory_total: number;
    status: string;
    status_label?: string;
    can_fulfil_independently?: boolean;
    needs_partner_for_capacity?: boolean;
    why_recommended?: string;
  };
}

export interface RequirementRow {
  id: number;
  opportunity_id: number;
  sort_order: number;
  name: string;
  description: string;
  category: string;
  level: "mandatory" | "preferred" | "optional";
  source_document_id: number | null;
  source_page: number | null;
  supporting_text: string | null;
  confidence: number | null;
  confidence_source?: string | null;
  /** What the confidence number means, in words; "no confidence estimate" when a wording rule found it. */
  confidence_label?: string | null;
  ocr_confidence?: number | null;
  ocr_confidence_basis?: string | null;
  source_locator?: Locator | null;
  extraction_method: string;
  quote_verified: boolean;
  /** A machine rule the engine evaluates against the business's records. Null means a person must review it. */
  check: Record<string, unknown> | null;
}

export interface MatchedRequirement {
  id: number;
  name: string;
  description: string;
  category: string;
  level: "mandatory" | "preferred" | "optional";
  outcome: MatchOutcome;
  outcome_label?: string;
  reason: string;
  source_page?: number | null;
  source_locator?: Locator | null;
  supporting_text?: string | null;
  confidence?: number | null;
  confidence_label?: string | null;
  ocr_confidence?: number | null;
  ocr_confidence_basis?: string | null;
  quote_verified?: boolean;
  /** False when no rule evaluates this requirement: a person has to read the source and decide. */
  has_rule?: boolean;
  evidence?: EvidenceRef[] | string | null;
  shortfall?: string | { required?: number; have?: number; short_by?: number; unit?: string } | null;
}

export interface MatchDetail {
  fit: number;
  uncapped_fit: number;
  mandatory: { met: number; total: number; coverage: number };
  status: string;
  status_label: string;
  can_fulfil_independently?: boolean;
  needs_partner_for_capacity?: boolean;
  why_recommended?: string;
  requirements: MatchedRequirement[];
  by_category: Record<string, { met: number; total: number }>;
  category_labels: Record<string, string>;
  explanation: string;
  roadmap: Array<{
    requirement: string;
    action: string;
    fit_before: number;
    fit_after: number;
  }>;
}

export interface PipelineStep {
  step: string;
  label: string;
  hint: string;
  status: "done" | "running" | "pending" | "failed" | "skipped";
  seconds: number | null;
  detail: string | null;
}

/** What read a file and what it could and could not measure. */
export interface ReaderInfo {
  engine: "azure_di" | "local";
  engine_label: string;
  model: string | null;
  models_used: string[];
  /** Mean confidence of the reading service's own word recognition, when it reports one. It says how clearly the
   * service read the words, not whether the content is true. */
  ocr_confidence: { mean: number; min: number; words: number; pages: number } | null;
  fallback: { from: string; reason: string; label: string } | null;
}

export interface ExtractedTable {
  index: number;
  pages: number[];
  page: number | null;
  row_count: number;
  column_count: number;
  header: string[];
  rows: string[][];
}

export interface DocumentStructure {
  engine?: string;
  model?: string;
  api_version?: string | null;
  tables?: ExtractedTable[];
  paragraph_roles?: Record<string, number>;
  /** Contract header fields read by a reading service, each with the service's own confidence. AI-extracted: not verified. */
  key_fields?: Record<string, { value: unknown; confidence: number | null; page: number | null }> | null;
  ocr_confidence?: ReaderInfo["ocr_confidence"];
  worksheets?: Array<{ page: number; name: string; blocks: number; data_rows: number; columns: string[] }>;
  worksheet_headings?: unknown;
  cell_references?: string;
  notes?: string[];
  fallback?: ReaderInfo["fallback"];
}

export interface DocumentDetail {
  id: number;
  document_name: string;
  document_type: "evidence" | "procurement";
  sme_id: number | null;
  opportunity_id: number | null;
  page_count: number | null;
  size_bytes: number;
  mime_type: string | null;
  processing_status: string;
  extraction_method: string | null;
  is_demo: boolean;
  source_kind: "pdf" | "docx" | "xlsx" | "image" | null;
  reader: ReaderInfo;
  document_structure: DocumentStructure | null;
  sheets: Array<{ page: number; name: string; blocks: number; data_rows: number; columns: string[] }>;
  page_images: "pdf" | "image" | null;
  progress: { steps: PipelineStep[]; notes: Array<{ detail: string }>; error: string | null };
  chunk_count: number;
  pages_text: Array<{ page: number | null; text: string }>;
  /** Every passage stored from the file, with the locator that says where in the file it was taken from. */
  passages: Array<{ chunk_id: number; index: number; page: number | null; text: string; section: string | null; locator: Locator | null }>;
  opportunity: { id: number; code: string; title: string; district_name: string } | null;
  requirements: RequirementRow[];
  match: MatchDetail | null;
  suggestions?: EvidenceSuggestions | null;
}

export interface WorksheetView {
  page: number;
  sheet: string;
  columns: string[];
  /** The row the reader took the column names from; null when the sheet has no table. */
  header_row: number | null;
  /** `cells_detail` pairs each column index with its text, so a sparse row keeps its column. */
  rows: Array<{
    row: number;
    /** `sheet_header` is the column-name row, `sheet_row` a data row, `sheet_text` a line of text. */
    kind: "sheet_header" | "sheet_row" | "sheet_text";
    cells: string;
    text: string;
    values: string[];
    cells_detail: Array<[number, string]>;
  }>;
}

export interface EvidenceSuggestions {
  detected_type: string;
  detected_type_label: string;
  requires_user_confirmation: boolean;
  summary: string;
  certifications: Array<{
    standard: string;
    certification_name: string;
    certificate_no: string | null;
    page: number;
    quote: string;
    locator?: Locator | null;
    confirmed: boolean;
  }>;
  capabilities: Array<{
    category: string;
    name: string;
    tolerance_mm: number | null;
    page: number;
    quote: string;
    locator?: Locator | null;
    confirmed: boolean;
  }>;
  profile_facts: Array<{
    field: string;
    label: string;
    value: number | string;
    unit: string;
    page: number;
    quote: string;
    locator?: Locator | null;
    confirmed: boolean;
  }>;
  suggested_criteria: Array<{
    criterion_code: string;
    criterion_name: string;
    page: number;
    quote: string;
    locator?: Locator | null;
    confirmed: boolean;
  }>;
}

/* ---------------------------------------------------------------- evidence search */

export type SearchSignal = "both" | "lexical" | "semantic" | "none";

/** Where a passage came from, precise enough to open the file at that spot. */
export interface SourceRef {
  page: number | null;
  /** Present for spreadsheet rows; a page in a PDF has none of them. */
  sheet?: string | null;
  row?: number | null;
  cells?: string | null;
  table?: number | null;
  locator: Locator | null;
  document_id: number;
  document_name: string;
  document_type: "evidence" | "procurement";
  /** Set by the search service; absent on a reference the interface builds itself. */
  has_page_image?: boolean;
}

export interface SearchHit {
  score: number;
  lexical: number;
  vector: number;
  lexical_rank: number | null;
  vector_rank: number | null;
  matched_terms: Array<[string, number]>;
  coverage: number;
  identifiers: string[];
  /** Which method(s) ranked the passage: both, wording only, meaning only, or neither. */
  signal: SearchSignal;
  rank: number;
  strategy: string;
  explanation: string;
  rerank_score?: number;
  chunk: {
    chunk_id: number;
    index: number;
    document_id: number;
    document_name: string;
    document_type: "evidence" | "procurement";
    page: number | null;
    text: string;
    section?: string | null;
    context?: string | null;
    sheet?: string | null;
    row?: number | null;
    locator: Locator | null;
  };
  source: SourceRef;
}

export interface SearchMeta {
  strategy: string | null;
  lexical?: string | null;
  semantic?: string | null;
  semantic_is_model?: boolean;
  fusion?: string | null;
  rerank?: boolean;
  minimum_match?: string;
  passages_searched: number;
  documents_searched: number;
  filters: { document_type: string | null; document_ids: number[] | null };
}

export interface SearchResponse {
  hits: SearchHit[];
  meta: SearchMeta;
}

export interface ReviewDecision {
  decision: "supports" | "does_not_support";
  note: string | null;
  reviewed_by: string | null;
  document_id: number | null;
  reviewed_at: string | null;
}

/** What a person decided about one buyer requirement, and what is on file for it. */
export interface RequirementEvidence {
  records: Array<{
    id: number;
    document_id: number;
    document_name: string;
    page: number | null;
    locator: Locator | null;
    status: string;
    origin: Origin | null;
    verified_by: string | null;
    verification_date: string | null;
    text: string | null;
    note: string | null;
    source_kind: string | null;
  }>;
  met_with_evidence?: boolean;
  human_review?: { decision: string; note: string | null; reviewed_by: string | null } | null;
  requirement: RequirementRow;
}

/* ---------------------------------------------------------------- knowledge graph */

export interface GraphBusiness {
  type: "sme";
  label: string;
  sme_id: number;
  code: string;
  district: string;
  district_name: string;
  sector: string;
  capacity: number | null;
  capacity_unit: string | null;
  unit_cost: number | null;
  is_demo?: boolean;
}

export interface HowPath {
  node: string;
  node_key?: string;
  kind: string;
  relation: string;
  status?: string | null;
  alternative?: boolean;
  document?: string | null;
}

export interface PartnerSuggestion extends GraphBusiness {
  corridor_distance: number;
  closes: Array<{
    requirement_id: number;
    requirement: string;
    level: string;
    opportunity_code: string;
    opportunity_id: number;
    how: HowPath[];
  }>;
  readiness_gaps: Array<{ code: string; criterion: string; how: HowPath[] }>;
  capacity_relevant: boolean;
  mandatory_closed: number;
  preferred_closed: number;
  readiness_gaps_closed: number;
  score: number;
  /** One sentence, in plain words, on why this business complements yours. */
  why: string;
}

export interface PartnersResponse {
  lead: GraphBusiness;
  scope: { opportunity_id: number | null; opportunities: string[] };
  gaps: Array<{ requirement_id: number; name: string; requirement: string; level: string; opportunity_code: string; has_rule: boolean; kind: string; closers: number }>;
  gaps_no_business_meets: Array<{ requirement_id: number; name: string; level: string; opportunity_code: string; closers: number }>;
  needs_human_review: Array<{ requirement_id: number; requirement: string; level: string; opportunity_code: string; has_rule: boolean; kind: string }>;
  partners: PartnerSuggestion[];
  partners_found: number;
  counts: { nodes: number; edges: number };
}

export interface GraphNode {
  key: string;
  type: "sme" | "requirement" | "certification" | "capability" | "practice" | "constraint" | "document" | "opportunity" | "criterion" | "district";
  label: string;
  sme_id?: number;
  code?: string;
  district?: string;
  district_name?: string;
  sector?: string;
  capacity?: number | null;
  capacity_unit?: string | null;
  unit_cost?: number | null;
  is_demo?: boolean;
  requirement_id?: number;
  opportunity_id?: number;
  /** Set on requirement nodes by the view builder. */
  opportunity_code?: string;
  level?: string;
  category?: string;
  page?: number | null;
  has_rule?: boolean;
  standard?: string;
  role?: "lead" | "partner";
}

export interface GraphEdge {
  source: string;
  target: string;
  relation: string;
  kind: "meets" | "lacks" | "requires" | "closes" | "reviewed";
  label: string;
  status?: string | null;
  document?: string | null;
}

export interface GraphView {
  nodes: GraphNode[];
  edges: GraphEdge[];
  partners: PartnerSuggestion[];
  gaps: PartnersResponse["gaps"];
  counts: { nodes_shown: number; edges_shown: number; nodes_total: number; edges_total: number };
}

export interface CertificateHolders {
  standard: string;
  verified_only: boolean;
  holders: Array<GraphBusiness & { status: string | null; expiry_date: string | null; expired: boolean; document?: string | null }>;
  required_by: Array<{ key: string; label: string; opportunity_code: string; level: string }>;
  not_current: { declared: number; expired: number };
  counts: { nodes: number; edges: number };
}

export interface Contributors {
  opportunity: { id: number; code: string; title: string; required_capacity: number | null; capacity_unit: string | null };
  requirements: Array<{
    requirement_id: number;
    requirement: string;
    level: string;
    category: string;
    has_rule: boolean;
    met_by: Array<GraphBusiness & { how: HowPath[] }>;
  }>;
  suppliers: Array<GraphBusiness & { mandatory_met_alone: number; mandatory_total: number }>;
  requirements_no_business_meets: Array<{ requirement_id: number; requirement: string; level: string }>;
  counts: { nodes: number; edges: number };
}

/* ---------------------------------------------------------------- the solver's report */

export type ConstraintStatus = "satisfied" | "unmet" | "not_applicable";

export interface PlanConstraint {
  code: string;
  label: string;
  status: ConstraintStatus;
  detail: string;
}

export interface ConsortiumMemberPlan {
  sme_id: number;
  name: string;
  district: string;
  role: "lead" | "partner";
  allocated: number;
  available: number;
  unit_cost: number;
  cost: number;
  capacity_status: string;
  verified_quality: boolean;
  closes: string[];
  corridor_distance: number;
}

export interface ConsortiumPlan {
  objective: string;
  objective_label: string;
  summary: string;
  headroom_pct: number;
  /** The verdict on the volume alone. */
  feasibility: "feasible" | "shortfall";
  /** Short label for the whole plan: "Feasible" only when every rule in the list is satisfied. */
  feasibility_label: string;
  /** What the plan amounts to as a whole: every rule satisfied, mandatory requirements still open, or volume short. */
  verdict?: "complete" | "requirements_open" | "shortfall" | "incomplete";
  verdict_label?: string;
  requirements_open?: boolean;
  solver: string;
  /** The optimisation solver's own result: OPTIMAL, FEASIBLE, INFEASIBLE or UNKNOWN. Never written by a language model. */
  solver_status: "OPTIMAL" | "FEASIBLE" | "INFEASIBLE" | "UNKNOWN" | string;
  /** The same result in a sentence a person can read. */
  solver_outcome?: string;
  /** When the target could not be reached, the status of the relaxed problem that produced the shown group. */
  best_effort_status?: string | null;
  solver_wall_time_ms?: number | null;
  target_wall_time_ms?: number | null;
  /** One line per constraint: whether this plan satisfies it, checked against the plan's own numbers. */
  constraints?: PlanConstraint[];
  constraints_summary?: { satisfied: number; unmet: number; not_applicable: number };
  required: number;
  target: number;
  total_capacity: number;
  total_available?: number;
  unallocated_capacity?: number;
  headroom: number;
  shortfall: number;
  estimated_cost: number;
  members: ConsortiumMemberPlan[];
  unfulfilled: Array<{ id: string | number; requirement_id?: number; name: string }>;
  candidate_notes: string[];
  explanation: string;
  plain_summary?: string;
}

/* ---------------------------------------------------------------- services and search quality */

export interface SystemCapabilities {
  document_intelligence: {
    configured: boolean;
    engine: "azure_di" | "local";
    engine_label: string;
    layout_model: string;
    contract_model: string | null;
    api_version: string;
    model_plan: Record<string, Record<string, string[]>> | null;
    accepts: string[];
    note: string | null;
  };
  retrieval: {
    strategies: string[];
    default_strategy: string;
    fusion: string;
    lexical: string;
    rerank: string | null;
    minimum_match?: string;
    weights?: string;
    encoder: string;
    encoder_kind: string;
    embedding: { provider: string; kind: string; is_semantic: boolean; dimension: number | null; label: string; note: string | null };
  };
  knowledge_graph: { storage: string; storage_label: string; role: string };
  solver: { name: string; version: string | null; available: boolean; role: string };
  language_model: { configured: boolean; model: string | null; used_for: string[]; never_used_for: string[]; note: string | null };
  /** Limits the server enforces, so the interface can state them without hard-coding a number. */
  limits?: { max_upload_bytes: number; max_upload_label: string; max_members_per_consortium: number };
  database: string;
}

export interface RetrievalEvaluation {
  label: string;
  queries: number;
  k: number;
  corpus: { passages: number; documents: number };
  encoder: string;
  encoder_is_semantic_model: boolean;
  strategies: Record<string, { recall_at_k: number; mrr: number; ndcg_at_k: number; top1_rate: number }>;
  default_strategy: string;
  failures: Array<{ id: string; query: string; type: string; other_strategies: Record<string, number | null> }>;
  complementarity: { missed_by_lexical_found_by_semantic: string[]; missed_by_semantic_found_by_lexical: string[] };
  unresolved_targets: unknown[];
  per_query: unknown[];
}

export interface ConsortiumCandidate {
  id: number;
  code: string;
  name: string;
  sector: string;
  district: string;
  district_name: string;
  capacity: number;
  capacity_unit: string | null;
  unit_cost: number;
  capacity_status: string;
  verified_quality: boolean;
  covers: Record<string, boolean>;
  eligible: boolean;
  ineligible_reason: string | null;
}
