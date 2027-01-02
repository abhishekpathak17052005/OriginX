export interface VerificationSource {
  source: string;
  title?: string;
  description?: string;
  url?: string;
  published_at?: string;
  publishedAt?: string;
  published?: string;
  date?: string;
  similarity_score?: number;
  semantic_relevance_score?: number;
  stance_label?: "supports" | "contradicts" | "related" | "unrelated";
  stance_confidence?: number;
  article_quality_score?: number;
}

export interface ScoreBreakdown {
  mean_article_quality: number;
  trusted_ratio: number;
  support_ratio: number;
  contradiction_ratio: number;
}

export interface VerifyClaimResponse {
  status: string;
  message?: string;
  claim?: string;
  verification_result: string;
  verdict: string;
  credibility_score: number | null;
  summary: string;
  articles_found: number;
  sources: VerificationSource[];
  score_breakdown?: ScoreBreakdown;
  evidence_graph?: EvidenceGraph;
  warning?: string;
}

export type ReasoningLabel = "support_candidate" | "contradiction_candidate" | "insufficient";
export interface ReasoningQuantity {
  surface: string; value: string; unit: string; canonical_value: string; dimension: string; frame: string;
}
export interface ContextFrame {
  property: string; subject: string; target: string | null; time: string | null; purpose: string | null;
  negated: boolean; language: string; grammar: string;
  measurement: {surface: string; dimension: string; canonical_values: string[]; has_rounded_alternative: boolean; approximate_alternative?: boolean};
}
export interface ReasoningResult {
  label: ReasoningLabel; rule: string; explanation: string; reporting: string;
  quantity_comparison: { claim: ReasoningQuantity; passage: ReasoningQuantity; equal: boolean } | null;
  baseline?: {label: ReasoningLabel; rule: string};
  contextual_alignment?: {claim: ContextFrame; passage: ContextFrame; scope_matches: boolean; measurement_match: boolean | null} | null;
}
export interface ReasoningSummary {
  version: string; method: string; passage_counts: Record<ReasoningLabel, number>;
  passages_returned: number; passages_total: number;
  groups_with_support_candidates: number; groups_with_contradiction_candidates: number; groups_with_both: number;
  limitations: string[];
}
export interface ReasoningReport {
  version: string; method: string; claim: string; provenance: "synthetic" | "submitted";
  rows: (ReasoningResult & { text: string })[]; counts: Record<ReasoningLabel, number>; limitations: string[];
  baseline_counts?: Record<ReasoningLabel, number>; nli_status?: "unavailable"; nli_message?: string; nli_review?: string[];
  nli: { status: string; model: string; revision: string; limitations: string; rows: {
    status: string; prediction: "entailment" | "contradiction" | "neutral" | null;
    scores: Record<"entailment" | "contradiction" | "neutral", number> | null;
  }[] } | null;
}
export function analyzeEvidenceReasoning(input: {
  mode: "synthetic" | "submitted"; language?: "en" | "hi" | "mr";
  claim?: string; passages?: string[]; comparison?: "rules" | "rules_and_nli" | "contextual" | "contextual_and_nli";
}): Promise<ReasoningReport> {
  return requestJson<ReasoningReport>("/analysis/evidence-reasoning", {
    method: "POST", body: JSON.stringify(input), signal: AbortSignal.timeout(90000),
  });
}
export type ProvenanceMode = "synthetic" | "submitted" | "approved_fetch";
export interface ProvenanceInput {
  url?: string; title: string; publisher: string; author?: string; published_at?: string; modified_at?: string;
  role: "primary" | "secondary" | "unknown"; body: string; links: string[];
}
export interface ProvenanceDocument {
  id: string; url: string | null; title: string; publisher: string | null; author: string | null;
  declared_role: string; publication: {raw: string | null; precision: "unknown" | "date" | "timestamp"; start: string | null; end: string | null};
  modified_at_raw: string | null; declared_canonical: string | null; acquisition: string; extraction: string;
  retrieved_at: string | null; raw_sha256: string | null; raw_bytes: number | null;
  body_sha256: string; normalized_body_sha256: string; body_characters: number;
  passages: {start: number; end: number; passage_end: number; excerpt: string; excerpt_sha256: string; complete_passage: boolean; shared_terms: number; reasoning: ReasoningResult}[];
  passages_total: number;
}
export interface ProvenanceReport {
  version: string; reasoning_version?: string; mode: ProvenanceMode; claim: string; acquisition_status?: string;
  documents: ProvenanceDocument[];
  reference_edges: {source: string; target: string; basis: string}[];
  unresolved_references: {source: string; url: string | null; reason: string; basis: string}[];
  dependency_edges: {a: string; b: string; reasons: string[]; shingle_jaccard: number | null}[];
  groups: {id: string; members: string[]; status: string}[];
  earliest_candidates: string[]; primary_review_leads: string[]; failures: {source_id: string; reason: string}[];
  coverage: {documents: number; duplicate_observations: number; dated_documents: number; unknown_dates: number; possible_groups: number; passages_returned: number; passages_total: number; support_candidates: number; contradiction_candidates: number; insufficient_passages: number};
  limitations: string[];
}
export function analyzeSourceProvenance(input: {mode: ProvenanceMode; claim?: string; documents?: ProvenanceInput[]; source_ids?: string[]; authorized?: boolean}): Promise<ProvenanceReport> {
  return requestJson<ProvenanceReport>("/analysis/source-provenance", {method: "POST", body: JSON.stringify(input), signal: AbortSignal.timeout(90000)});
}
export function getApprovedProvenanceSources(): Promise<{status: string; sources: {id: string; url: string}[]}> {
  return requestJson("/analysis/provenance-sources", {signal: AbortSignal.timeout(15000)});
}
export type EvidenceSignal = "support_cue" | "challenge_cue" | "mixed_cues" | "related" | "unmatched";
export interface EvidencePassage {
  field: "title" | "description"; text: string; lexical_recall: number; shared_terms: string[];
  support_cues: string[]; challenge_cues: string[]; mutation_signals: string[]; eligible: boolean; reasoning?: ReasoningResult;
}
export interface EvidenceNode {
  id: string; kind: "claim" | "variant" | "article" | "source" | "group"; label: string;
  text?: string; title?: string; description?: string; url?: string | null; domain?: string | null;
  source_snapshot?: {kind: "displayed_snippet"; sha256: string};
  text_truncated?: boolean; publisher?: string; reported_publisher?: string; source_id?: string; duplicate_observations?: number;
  published_at?: string | null; date_precision?: "date" | "timestamp" | null; date_raw?: string | null;
  signal?: EvidenceSignal; passages?: EvidencePassage[]; passages_total?: number; relevance?: number; group_id?: string;
}
export interface EvidenceEdge {
  source: string; target: string; kind: EvidenceSignal | "reported_publisher" | "possible_dependence" | "narrative_candidate";
  semantic_similarity?: number | null; lexical_similarity?: number; mutation_signals?: string[]; candidate_basis?: string;
}
export interface EvidenceGraph {
  version: string; claim_id: string; provenance: "newsapi" | "cached_newsapi" | "synthetic";
  provider_status: "available" | "unavailable" | "synthetic"; retrieved_at: string | null; generated_at: string;
  nodes: EvidenceNode[]; edges: EvidenceEdge[];
  groups: Array<{id: string; article_ids: string[]; status: "possible_shared_provenance" | "independence_not_verified"; links: Array<{a: string; b: string; reasons: string[]}>}>;
  timeline: string[]; claim_dna: ClaimDna | null; reasoning?: ReasoningSummary;
  review: {state: "provider_unavailable" | "conflicting_cues" | "one_sided_cues" | "no_directional_cues"; groups_with_support_cues: number; groups_with_challenge_cues: number; groups_with_both: number};
  coverage: {input_records: number; records_examined: number; unique_articles: number; duplicate_observations: number; reported_publishers: number; possible_dependence_groups: number; dated_articles: number; citable_articles: number; signals: Record<EvidenceSignal, number>};
  limitations: string[];
}

export interface DomainSecurityResult {
  url: string;
  domain?: string;
  domain_risk: "high" | "medium" | "low" | "unknown";
  reason: string;
  metadata?: {
    ip_address?: string | null;
    page_title?: string | null;
    redirect_hops?: number | null;
    registrar?: string | null;
    dns_a?: string[];
    dns_mx?: string[];
    ssl_expiry?: string | null;
    ssl_valid?: boolean | null;
    location?: string | null;
    country?: string | null;
    country_code?: string | null;
    isp?: string | null;
    domain_created_at?: string | null;
    domain_expires_at?: string | null;
    domain_age_days?: number | null;
  };
}

export interface DomainSecurityResponse {
  results: DomainSecurityResult[];
}

export interface RedditEdge {
  source: string;
  target: string;
  weight: number;
}

export interface RedditNode {
  id: string;
  label?: string;
  event_count?: number;
  is_patient_zero?: boolean;
  is_earliest_observed?: boolean;
  is_top_amplifier?: boolean;
}

export interface RedditTimelineEvent {
  title: string;
  detail: string;
  username?: string | null;
  summary?: string | null;
  time?: string | null;
  subreddit?: string | null;
  metadata?: string | null;
  metric?: string | null;
  dot_color?: string | null;
  line_color?: string | null;
}

export interface PropagationEvent {
  user_id: string;
  claim_text: string;
  timestamp?: string | null;
  narrative_key?: string | null;
  url?: string | null;
  domain?: string | null;
  subreddit?: string | null;
}

export type ClaimDnaMode = "auto" | "semantic" | "lexical";

export interface ClaimDna {
  version: string;
  method: string;
  requested_mode: ClaimDnaMode;
  semantic: {status: "ready" | "not_requested" | "not_configured" | "unavailable" | "partial"; model: string; revision: string | null; threshold: number; truncated_variant_ids: string[]; warning: string | null};
  variants: Array<{id: string; text: string; occurrences: number; script_profile: string}>;
  candidate_links: Array<{source: string; target: string; similarity: number; semantic_similarity: number | null; lexical_similarity: number; candidate_basis: "semantic" | "lexical" | "semantic_and_lexical"; cross_script: boolean; semantic_input_truncated: boolean; shared_terms: string[]; added_terms: string[]; removed_terms: string[]; mutation_signals: string[]}>;
  coverage: {variants_compared: number; total_variants: number; candidate_links_returned: number; candidate_links_total: number; pairs_evaluated: number; semantic_pairs_evaluated: number; cross_script_candidate_links: number};
  limitation: string;
}

export interface NarrativeObservation {
  platform?: string; user_id?: string | null; event_id?: string | null; parent_event_id?: string | null;
  timestamp?: string | null; permalink?: string | null; claim_text: string;
}
export interface NarrativeEvent {
  id: string; platform: string; external_id: string | null; parent_external_id: string | null; user_id: string;
  claim_text: string; timestamp: string | null; timestamp_raw: string | null; permalink: string | null;
  variant_id: string; observations: number; account_id: string | null; parent_status: string; parent_id?: string;
}
export interface NarrativeVariant {
  id: string; text: string; observations: number; dated_observations: number; accounts: number; platforms: string[];
  first_observed: string | null; last_observed: string | null; first_event_ids: string[]; event_ids: string[];
}
export interface NarrativeRelationship {
  source: string; target: string; kind: "similarity_candidate"; temporal_relation: "ordered" | "tied" | "unknown";
  earlier_variant: string | null; later_variant: string | null; gap_seconds: number | null;
  candidate_basis: string; semantic_similarity: number | null; lexical_similarity: number; cross_script: boolean;
  mutation_signals: string[]; added_terms: string[]; removed_terms: string[];
}
export interface NarrativeRecordedLink {
  source: string; target: string; kind: "recorded_parent_reference"; elapsed_seconds: number;
  variant_relation: "same_variant" | "related_candidate" | "different_or_unassessed"; mutation_signals: string[]; cross_account: boolean;
}
export interface NarrativeBucket {
  start: string; end_exclusive: string; observations: number; active_accounts: number; new_variants: number;
  cumulative_observations: number; cumulative_variants: number; cumulative_accounts: number; event_ids: string[];
}
export interface NarrativeEvolution {
  version: string; provenance: "synthetic" | "submitted" | "reddit"; provider_status: "synthetic" | "available" | "partial" | "unavailable";
  collection: {scope?: string; query?: string; started_at?: string; completed_at?: string; requested_posts?: number; requested_comments_per_post?: number; posts_returned?: number; comments_returned?: number; comment_requests_attempted?: number; comment_requests_failed?: number; comment_requests_skipped?: number} | null;
  coverage: {
    input_records: number; records_examined: number; records_excluded_by_limit: number; duplicate_records_collapsed: number;
    conflicting_records_excluded: number; conflicting_ids: Array<{platform: string; external_id: string; records_excluded: number}>;
    blank_records_excluded: number; oversized_records_excluded: number; unidentified_records_retained: number; unique_observations: number;
    dated_observations: number; undated_observations: number; unknown_account_observations: number; distinct_platform_accounts: number;
    unique_variants: number; variants_compared: number; possible_relationships_returned: number; possible_relationships_total: number;
    mutation_candidates: number; recorded_parent_links: number; parent_references_unresolved: number; parent_rejection_reasons: Record<string,number>;
  };
  events: NarrativeEvent[]; variants: NarrativeVariant[]; claim_dna: ClaimDna;
  candidate_relationships: NarrativeRelationship[]; recorded_links: NarrativeRecordedLink[];
  platforms: Array<{platform: string; observations: number; dated_observations: number; unique_accounts: number; variants: number}>;
  reply_activity: Array<{account_id: string; user_id: string; platform: string; observations: number; recorded_replies: number; distinct_other_replying_accounts: number}>;
  reply_activity_total_accounts: number;
  timeline: {bucket_seconds: number | null; buckets: NarrativeBucket[]; scope: string};
  earliest_observed: {timestamp: string; event_ids: string[]} | null; limitations: string[];
}
export interface NarrativeEvolutionRequest {
  mode: "synthetic" | "submitted" | "reddit"; comparison?: ClaimDnaMode; events?: NarrativeObservation[];
  query?: string; post_limit?: number; comments_per_post?: number; time_filter?: string;
}

export type RiskState = "insufficient" | "routine" | "watch" | "review_now";
export type RiskScenario = "surge" | "steady" | "gap";
export interface RiskObservation { event_id: string; timestamp: string; claim_text: string; }
export interface MonitoringWindow { start: string; coverage: "complete" | "partial" | "missing"; events: RiskObservation[]; }
export interface RiskImport { scope: string; reference_claim: string; window_minutes: 15 | 30 | 60; windows: MonitoringWindow[]; }
export type RiskRequest = {mode: "synthetic"; scenario: RiskScenario} | ({mode: "submitted"} & RiskImport);
export interface RiskWindow {
  start: string; end_exclusive: string; declared_coverage: MonitoringWindow["coverage"]; eligible: boolean;
  observed_records: number; comparable_count: number | null; input_records: number; duplicates_collapsed: number;
  invalid_rows: number; conflicting_rows: number; reused_rows: number; event_ids: string[];
  new_mutation_candidates: Array<{variant_id: string; text: string; similarity: number; signals: string[]; event_ids: string[]}>;
  baseline: {window_starts: string[]; counts: number[]; median: number; mad: number; total: number; surge_threshold: number} | null;
  projection: {target_start: string; target_end_exclusive: string; projected_count: number; persistence_count: number;
    recent_increments: number[]; reference_threshold: number; crosses_threshold: boolean} | null;
  state: RiskState; reasons: string[];
}
export interface RiskReport {
  version: string; provenance: "synthetic" | "submitted"; scenario?: RiskScenario; scope: string; reference_claim: string;
  window_minutes: number; coverage_authority: string; rules: Record<string,number>; windows: RiskWindow[]; latest: RiskWindow;
  backtest: {issued: number; evaluated: number; skipped_incomplete_next_window: number; pending: number;
    projection_mae: number | null; persistence_mae: number | null; crossing_hits: number; false_crossing_alerts: number;
    missed_crossings: number; evaluations: Array<{issued_at: string; target_start: string; actual_count: number; projected_count: number;
      persistence_count: number; reference_threshold: number; projected_crossing: boolean; observed_crossing: boolean}>};
  limitations: string[];
}

export type MediaScenario = "edited" | "recompressed" | "identical";
export interface MediaInput {data: string; mime?: "image/jpeg" | "image/png" | "image/webp";}
export type MediaRequest = {mode:"synthetic"; scenario:MediaScenario} |
  {mode:"submitted";image:MediaInput;reference?:MediaInput};
export interface MediaDifference {
  width:number; height:number; mean_absolute_rgb_difference:number; changed_pixel_percent:number;
  changed_pixel_threshold:number; visual_amplification:number; heatmap:string;
}
export interface MediaImage {
  sha256:string; raster_sha256:string; dhash64:string; dhash_detail_sufficient:boolean;
  byte_count:number; format:string; mime:string; width:number; height:number; normalized_width:number; normalized_height:number;
  metadata:{exif_present:boolean;orientation:number|null;capture_time_as_written:string|null;capture_time_zone_verified:boolean;
    gps_tag_present:boolean;icc_profile_present:boolean;software_tag_present:boolean;status:string};
  preview:string; jpeg_residual:(MediaDifference&{quality:number;method:string})|null;
}
export type MediaRelation = "identical_file" | "identical_decoded_raster" | "visual_similarity_candidate" | "no_near_match_signal";
export interface MediaReport {
  version:string; provenance:"synthetic"|"submitted"; scenario?:MediaScenario; demo_ground_truth?:string; analyzed_at:string;
  image:MediaImage; reference:MediaImage|null;
  comparison:{relation:MediaRelation;dhash_distance:number;dhash_bits:number;candidate_max_distance:number;
    detail_sufficient:boolean;aspect_compatible:boolean;same_normalized_dimensions:boolean;difference:MediaDifference|null}|null;
  limits:{max_bytes_per_image:number;max_pixels_per_image:number;preview_max_side:number};limitations:string[];
}

export interface EarliestObservation { user_id?: string; timestamp?: string; permalink?: string; scope?: string; }

export interface RedditAnalysis {
  patient_zero: string | null;
  earliest_observed?: EarliestObservation | null;
  claim_dna?: ClaimDna;
  spread_nodes: number;
  super_spreader: string | null;
  clusters: Array<{ cluster_id: string; event_count: number }>;
  graph: {
    nodes: string[];
    edges: RedditEdge[];
  };
  top_amplifier?: string | null;
  events_captured?: number;
  nodes?: RedditNode[];
  edges?: RedditEdge[];
  timeline?: RedditTimelineEvent[];
}

export interface RedditPropagationResponse {
  source: "reddit";
  query: string;
  events_count: number;
  events?: PropagationEvent[];
  nodes?: RedditNode[];
  edges?: RedditEdge[];
  events_captured?: number;
  patient_zero?: string | null;
  earliest_observed?: EarliestObservation | null;
  claim_dna?: ClaimDna;
  top_amplifier?: string | null;
  timeline?: RedditTimelineEvent[];
  analysis: RedditAnalysis;
  narrative_evolution?: NarrativeEvolution;
}

export interface AnomalyFinding {
  type: string;
  severity: "low" | "medium" | "high";
  score: number;
  accounts: string[];
  explanation?: string;
  domain?: string | null;
  narrative_key?: string | null;
}

export interface AnomalyDetectionResponse {
  events_count: number;
  anomalies: AnomalyFinding[];
}

export interface SuspiciousAccount {
  user_id: string;
  bot_risk_score: number;
  risk_level: "low" | "moderate" | "high";
  signals: string[];
}

export interface CoordinatedCluster {
  cluster_id: string;
  members: string[];
  shared_claim: string;
  cluster_risk_score: number;
}

export interface BotDetectionResponse {
  suspicious_accounts: SuspiciousAccount[];
  clusters: CoordinatedCluster[];
}

export interface TrendingNewsArticle {
  source: string;
  title: string;
  description: string;
  url: string;
  published_at: string;
  region: string;
  category: string;
}

export interface TrendingNewsResponse {
  generated_at: string;
  refresh_interval_minutes: number;
  trusted_only: boolean;
  trusted_source_count: number;
  skipped_untrusted_count: number;
  requested_country: string;
  local_country: string;
  category: string;
  articles_found: number;
  articles: TrendingNewsArticle[];
}

export interface DashboardTotals {
  total_verifications: number;
  true_claims: number;
  false_claims: number;
  uncertain_claims: number;
}

export interface DashboardChanges {
  total_verifications: string;
  true_claims: string;
  false_claims: string;
  uncertain_claims: string;
}

export interface DashboardRecentVerification {
  id: string;
  claim: string;
  score: number | null;
  status: string;
  created_at: string;
  sources: number;
}

export interface DashboardTrendingTopic {
  topic: string;
  count: number;
  trend: "up" | "down";
}

export interface DashboardSummaryResponse {
  generated_at: string;
  refresh_interval_seconds: number;
  totals: DashboardTotals;
  changes: DashboardChanges;
  recent_verifications: DashboardRecentVerification[];
  trending_topics: DashboardTrendingTopic[];
}

export interface HistoryVerificationItem {
  id: string;
  claim_text: string;
  verification_result: string;
  verdict: string;
  credibility_score: number | null;
  sources_count: number;
  created_at: string;
}

export interface HistoryVerificationsResponse {
  generated_at: string;
  refresh_interval_seconds: number;
  total: number;
  items: HistoryVerificationItem[];
}

const viteEnv = (import.meta as ImportMeta & { env?: Record<string, string> }).env;

function normalizeApiBaseUrl(value?: string): string {
  const raw = (value || "http://127.0.0.1:8000").trim();
  if (!raw) return "http://127.0.0.1:8000";

  const normalized = raw.replace(/\/$/, "");
  const ipv6WithProtocol = normalized.match(/^(https?:\/\/)(::1|[0-9a-f:]+)(:\d+)?$/i);
  if (ipv6WithProtocol && !ipv6WithProtocol[2].startsWith("[")) {
    const [, protocol, host, port = ""] = ipv6WithProtocol;
    return `${protocol}[${host}]${port}`;
  }

  const bareIpv6 = normalized.match(/^(::1|[0-9a-f:]+)(:\d+)?$/i);
  if (bareIpv6 && !normalized.includes("://")) {
    const [, host, port = ""] = bareIpv6;
    return `http://[${host}]${port}`;
  }

  return normalized;
}

const API_BASE_URL = normalizeApiBaseUrl(viteEnv?.VITE_API_BASE_URL);

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); this.name = "ApiError"; }
}

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && options?.body instanceof FormData;
  const headers = isFormData
    ? { ...(options?.headers || {}) }
    : {
        "Content-Type": "application/json",
        ...(options?.headers || {}),
      };

  const requestUrl = `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(requestUrl, {
      headers,
      ...options,
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (/invalid ipv6 url/i.test(message)) {
      throw new Error(`Invalid API URL: ${requestUrl}. Check VITE_API_BASE_URL and use brackets for IPv6 addresses, e.g. http://[::1]:8000.`);
    }
    throw error;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? (() => {
            const detail = (payload as {detail?: unknown}).detail;
            if (Array.isArray(detail)) return detail.slice(0, 4).map(issue =>
              `${Array.isArray(issue?.loc) ? issue.loc.join(".") : "Input"}: ${typeof issue?.msg === "string" ? issue.msg : "Invalid value"}`).join("; ");
            return typeof detail === "string" ? detail : "Invalid request";
          })()
        : `HTTP ${response.status}`;
    throw new ApiError(detail, response.status);
  }

  return payload as T;
}

export function compareClaimDna(claims: string[], mode: ClaimDnaMode = "auto"): Promise<ClaimDna> {
  return requestJson<ClaimDna>("/analysis/claim-dna", {
    method: "POST",
    body: JSON.stringify({ mode, events: claims.map((claim_text, index) => ({ user_id: "submitted", event_id: `input-${index + 1}`, claim_text })) }),
  });
}

export function investigateEvidence(input: {mode: "live" | "synthetic"; claim?: string; variants?: string[]}): Promise<EvidenceGraph> {
  return requestJson<EvidenceGraph>("/analysis/evidence-graph", {
    method: "POST", body: JSON.stringify(input),
  });
}

export function verifyClaim(text: string, language?: string): Promise<VerifyClaimResponse> {
  return requestJson<VerifyClaimResponse>("/verify-claim", {
    method: "POST",
    body: JSON.stringify({ text, language, include_evidence_graph: true }),
  });
}

export function extractTextFromImage(input: { imageData: string; contentType: string }): Promise<{ text: string }> {
  return requestJson<{ text: string }>("/analysis/ocr-image", {
    method: "POST",
    body: JSON.stringify({
      image_data: input.imageData,
      content_type: input.contentType,
    }),
  });
}

export function analyzeDomainSecurity(input: { url?: string; claim_text?: string }): Promise<DomainSecurityResponse> {
  return requestJson<DomainSecurityResponse>("/analysis/domain-security", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function analyzeMediaForensics(input: MediaRequest): Promise<MediaReport> {
  return requestJson<MediaReport>("/analysis/media-forensics", {method:"POST",body:JSON.stringify(input)});
}

export function analyzeRiskAlerts(input: RiskRequest): Promise<RiskReport> {
  return requestJson<RiskReport>("/analysis/risk-alerts", {method: "POST", body: JSON.stringify(input)});
}

export function analyzeNarrativeEvolution(input: NarrativeEvolutionRequest): Promise<NarrativeEvolution> {
  return requestJson<NarrativeEvolution>("/analysis/narrative-evolution", { method: "POST", body: JSON.stringify(input) });
}

export function analyzeRedditPropagation(input: {
  include_evolution?: boolean;
  query: string;
  limit?: number;
  include_comments?: boolean;
  comments_per_post?: number;
  sort?: string;
  time_filter?: string;
}): Promise<RedditPropagationResponse> {
  return requestJson<RedditPropagationResponse>("/analysis/reddit-propagation", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function analyzeAnomalies(events: PropagationEvent[]): Promise<AnomalyDetectionResponse> {
  return requestJson<AnomalyDetectionResponse>("/analysis/anomaly-detection", {
    method: "POST",
    body: JSON.stringify({ events }),
  });
}

export function analyzeBots(events: PropagationEvent[]): Promise<BotDetectionResponse> {
  return requestJson<BotDetectionResponse>("/analysis/bot-detection", {
    method: "POST",
    body: JSON.stringify({ events }),
  });
}

export function healthCheck(): Promise<{ status: string }> {
  return requestJson<{ status: string }>("/health");
}

export function getTrendingNews(input?: {
  limit?: number;
  country?: string;
  category?: string;
  local_country?: string;
}): Promise<TrendingNewsResponse> {
  const params = new URLSearchParams();
  if (typeof input?.limit === "number") params.set("limit", String(input.limit));
  if (input?.country) params.set("country", input.country);
  if (input?.category) params.set("category", input.category);
  if (input?.local_country) params.set("local_country", input.local_country);

  const suffix = params.toString() ? `?${params.toString()}` : "";
  return requestJson<TrendingNewsResponse>(`/analysis/trending-news${suffix}`);
}

export function getDashboardSummary(input?: { limit?: number }): Promise<DashboardSummaryResponse> {
  const params = new URLSearchParams();
  if (typeof input?.limit === "number") params.set("limit", String(input.limit));
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return requestJson<DashboardSummaryResponse>(`/dashboard/summary${suffix}`);
}

export function getHistoryVerifications(input?: { limit?: number }): Promise<HistoryVerificationsResponse> {
  const params = new URLSearchParams();
  if (typeof input?.limit === "number") params.set("limit", String(input.limit));
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return requestJson<HistoryVerificationsResponse>(`/history/verifications${suffix}`);
}

export interface MonthlyCountResponse {
  month: string;
  count: number;
}

export function getMonthlyVerificationCount(): Promise<MonthlyCountResponse> {
  return requestJson<MonthlyCountResponse>("/dashboard/monthly-count");
}

export interface DemoCaseReport {
  version: string;
  provenance: "synthetic";
  generated_at: string;
  case_title: string;
  claim: string;
  comparison_mode: "lexical";
  evidence: EvidenceGraph;
  narrative: NarrativeEvolution;
  risk: RiskReport;
  media: MediaReport;
  source_trail?: ProvenanceReport;
  runtime_ms: number;
  limitations: string[];
}

export function runDemoCase(): Promise<DemoCaseReport> {
  return requestJson<DemoCaseReport>("/analysis/demo-case", {
    method: "POST",
    body: JSON.stringify({ mode: "synthetic" }),
    signal: AbortSignal.timeout(30000),
  });
}


// Private investigation workspace. Bearer tokens are passed explicitly and never stored on disk.
export type CaseState = "open" | "in_review" | "closed";
export interface CaseSession { access_token: string; username: string; expires_at: number; token_type: "bearer" }
export interface CaseSummary {
  id: string; title: string; claim: string; state: CaseState; created_at: number; updated_at: number;
  expires_at: number; version: number; report_at: number | null; report_sha256: string | null; document_count: number;
}
export interface CaseDetail extends CaseSummary {
  notes: string;
  documents: {id: string; document: ProvenanceInput; body_sha256: string; created_at: number}[];
  audit: {seq: number; event: string; document_id: string | null; created_at: number}[];
  report: ProvenanceReport | null;
}
export function caseCapabilities() {
  return requestJson<{status: "disabled" | "configured_not_verified"; max_cases: number; max_documents_per_case: number; retention_options_days: number[]}>("/cases/capabilities", {credentials:"omit", signal: AbortSignal.timeout(10000)});
}
export function caseLogin(username: string, password: string) {
  return requestJson<CaseSession>("/cases/session/login", {method:"POST", body: JSON.stringify({username,password}), credentials:"omit", signal: AbortSignal.timeout(15000)});
}
function caseRequest<T>(path: string, token: string, method = "GET", data?: unknown): Promise<T> {
  return requestJson<T>(path, {method, credentials:"omit", headers: {"Content-Type":"application/json", Authorization: `Bearer ${token}`}, body: data === undefined ? undefined : JSON.stringify(data), signal: AbortSignal.timeout(90000)});
}
export const caseLogout = (token: string) => caseRequest<{status:string}>("/cases/session/logout",token,"POST");
export const listCases = (token: string) => caseRequest<{cases:CaseSummary[]}>("/cases",token);
export const readCase = (token:string,id:string) => caseRequest<CaseDetail>(`/cases/${id}`,token);
export const createCase = (token:string,input:{title:string;claim:string;retention_days:7|30|90;authorized:true}) => caseRequest<CaseDetail>("/cases",token,"POST",input);
export const changeCase = (token:string,id:string,input:{title:string;notes:string;state:CaseState;version:number}) => caseRequest<CaseDetail>(`/cases/${id}`,token,"PATCH",input);
export const addCaseDocument = (token:string,id:string,document:ProvenanceInput,version:number) => caseRequest<CaseDetail>(`/cases/${id}/documents`,token,"POST",{document,version,authorized:true});
export const deleteCaseDocument = (token:string,id:string,documentId:string,version:number) => caseRequest<CaseDetail>(`/cases/${id}/documents/${documentId}`,token,"DELETE",{version});
export const analyzeCase = (token:string,id:string,version:number) => caseRequest<CaseDetail>(`/cases/${id}/analyze`,token,"POST",{version});
export const deleteCase = (token:string,id:string,version:number) => caseRequest<{status:string}>(`/cases/${id}`,token,"DELETE",{version});

export type AgentMode = "demo" | "submitted" | "live";
export interface InvestigationAgentReport {
  version: string; mode: AgentMode; claim: string; provider: string; stop_reason: string;
  parts: {
    id: string; text: string;
    state: "conflicting_candidates" | "support_candidates_only" | "contradiction_candidates_only" | "insufficient";
    gap: string; support_ids: string[]; contradiction_ids: string[]; insufficient_count: number;
    relations: (ReasoningResult & { evidence_id: string })[];
  }[];
  evidence: {id: string; text: string; normalized_sha256: string; observations: {
    query_id: string | null; publisher: string | null; title: string | null; url: string | null;
    published_at: string | null; field: string; origin: string; exact_text: string;
  }[]}[];
  trace: {id: string; round: number; part_id: string; purpose: string; query: string; query_truncated: boolean;
    status: string; evidence_ids: string[]; returned: number; strategy?: string; page?: number; candidate_limit?: number; new_passages?: number; selected_observations?: number}[];
  coverage: {parts: number; unique_passages: number; observations: number; queries_attempted: number; conflicting_parts: number; insufficient_parts: number};
  budget: {max_parts: number; rounds: number; max_queries: number; max_results_per_query: number; max_followup_candidates?: number; query_timeout_seconds: number; max_unique_passages: number};
  limitations: string[];
}
export function runInvestigationAgent(input: {
  mode: AgentMode; claim?: string; passages?: string[]; allow_external_search?: boolean;
}): Promise<InvestigationAgentReport> {
  return requestJson<InvestigationAgentReport>("/analysis/investigation-agent", {
    method: "POST", body: JSON.stringify(input), signal: AbortSignal.timeout(75000),
  });
}

export interface SemanticReviewReport {
  version: string; status: "completed" | "unavailable"; message?: string;
  total_pairs: number; selected_pairs: number; unselected_pairs: number; completed_pairs: number; max_review_pairs: number;
  model: string; revision: string; counts: Record<string, number>; limitations: string[];
  directional_forward?: number; reciprocal_review_leads?: number; reverse_comparisons?: number;
  rows: {
    part_id: string; evidence_id: string; rule_label: ReasoningLabel; rule: string;
    forward: SemanticModelDirection; reverse: SemanticModelDirection | null;
    review_category: string; scope_markers: string[]; reciprocal_direction: "entailment" | "contradiction" | null;
  }[];
}
export interface SemanticModelDirection {
  status: "scored" | "abstained" | "input_too_long";
  prediction: "entailment" | "contradiction" | "neutral" | null;
  scores: Record<"entailment" | "contradiction" | "neutral", number> | null;
}
export function runInvestigationSemanticReview(claim: string, passages: string[]): Promise<SemanticReviewReport> {
  return requestJson<SemanticReviewReport>("/analysis/investigation-semantic-review", {
    method: "POST", body: JSON.stringify({claim, passages, allow_local_model: true}), signal: AbortSignal.timeout(120000),
  });
}

export interface EvidenceContextRecord { passage: string; question: string }
export interface EvidenceContextReport {
  version: string; question_weight: number; unique_passages: number; limitations: string[];
  records: (EvidenceContextRecord & { id: string; normalized_sha256: string })[];
  parts: {claim: string; rows: {
    evidence_id: string; answer_rank: number | null; context_rank: number | null;
    match_status: 'answer_and_question' | 'answer_only' | 'question_only' | 'no_lexical_match';
    answer_score: number; question_score: number;
    answer_terms: string[]; question_terms: string[]; missing_answer_terms: string[];
    answer_spans: {start: number; end: number; text: string}[];
    question_spans: {start: number; end: number; text: string}[];
    relation: ReasoningResult;
  }[]}[];
}
export function runEvidenceContext(claim: string, records: EvidenceContextRecord[]) {
  return requestJson<EvidenceContextReport>("/analysis/evidence-context", {
    method: "POST", body: JSON.stringify({claim, records}), signal: AbortSignal.timeout(30000),
  });
}

export type DiscoveryMode = 'plan' | 'local' | 'live';
export interface DiscoveryCoverage {matched: number; total: number; matched_terms: string[]; missing_terms: string[]}
export interface AdaptiveDiscoveryReport {
  version: string; mode: DiscoveryMode; claim: string; stop_reason: string; limitations: string[];
  parts: {id: string; text: string; initial: DiscoveryCoverage; final: DiscoveryCoverage; state: string;
    relations: (ReasoningResult & {evidence_id: string})[]; next_question: string}[];
  evidence: {id: string; text: string; normalized_sha256: string; origin: string; query_id: string | null;
    url: string | null; publisher: string; published_at: string; title: string}[];
  trace: {id: string; part_id: string; round: number; strategy: string; question: string; query: string;
    page: number | null; focus_terms: string[]; context_terms: string[]; missing_terms: string[];
    status: string; before: DiscoveryCoverage; after: DiscoveryCoverage; evidence_ids: string[]; returned_candidates: number}[];
  budget: {max_rounds: number; max_searches: number; max_new_per_search: number; query_timeout_seconds: number};
}
export function runAdaptiveDiscovery(input: {mode: DiscoveryMode; claim: string; seeds: string[]; pool: string[]; allow_external_search: boolean}) {
  return requestJson<AdaptiveDiscoveryReport>("/analysis/adaptive-discovery", {
    method: "POST", body: JSON.stringify(input), signal: AbortSignal.timeout(70000),
  });
}

export interface EvidenceQualityInput {passage:string; publisher:string; url:string; published_on:string}
export interface QualitySpan {start:number;end:number;text:string}
export interface QualityDate extends QualitySpan {value:string|null;kind:string}
export interface QualityNumber extends QualitySpan {value:string;unit:string}
export interface QualityRow {
  evidence_id:string;
  lexical:{matched:string[];missing:string[]};
  entities:{anchor:string;claim_span:QualitySpan;match:QualitySpan|null}[];
  dates:{claim:QualityDate;status:string;matches:QualityDate[]}[];
  passage_dates:QualityDate[];
  publication_dates:{record_number:number;published_on:string;relative_to_claim_dates:{claim_date:string;order:string}[]}[];
  numbers:{claim:QualityNumber;status:string;matches:QualityNumber[];other_literals:QualityNumber[]}[];
  passage_numbers:QualityNumber[];
  quotes:{claim_quote:QualitySpan;status:string;match:QualitySpan|null;context:QualitySpan|null}[];
  passage_quote_count:number;scope_markers:string[];
  cue_counts:{dates:number;numbers:number;claim_dates:number;claim_numbers:number;claim_quotes:number};
  relation:ReasoningResult;
}
export interface EvidenceQualityReport {
  version:string;claim:string;input_records:number;unique_passages:number;limitations:string[];
  records:{id:string;passage:string;normalized_sha256:string;observations:{record_number:number;publisher:string;url:string|null;published_on:string|null;exact_text:string}[]}[];
  parts:{id:string;claim:string;rows:QualityRow[];opposing_candidates:{support_id:string;challenge_id:string;direct_reciprocal_conflict:boolean;forward_rule:string;reverse_rule:string}[]}[];
}
export function runEvidenceQuality(claim:string, records:EvidenceQualityInput[], anchors:string[]) {
  return requestJson<EvidenceQualityReport>("/analysis/evidence-quality", {
    method:"POST",body:JSON.stringify({claim,records,anchors}),signal:AbortSignal.timeout(30000),
  });
}

export type HumanScope = "aligned"|"mismatch"|"uncertain"|"not_applicable";
export type HumanRelation = "entailment"|"contradiction"|"neutral"|"cannot_determine";
export type HumanReviewState = "waiting_first_pass"|"needs_adjudication"|"consensus_retain"|"adjudicated_retain"|"adjudicated_exclude";
export type HumanReviewRole = "owner"|"reviewer_a"|"reviewer_b"|"adjudicator";
export interface HumanJudgment {
  relation:HumanRelation; source_fidelity:"verified"|"issue"|"uncertain"; language_fidelity:"verified"|"issue"|"uncertain";
  clarity:"clear"|"ambiguous"; dimensions:Record<"entity"|"date"|"number"|"quotation",HumanScope>;
  rationale:string; independent:true; decision?:"retain"|"exclude";
}
export interface HumanReviewSummary {
  id:string;role:HumanReviewRole;state:HumanReviewState;case_state:CaseState;case_id:string|null;
  expires_at:number;created_at:number;submitted_count:number;own_submitted?:boolean;
}
export interface HumanReviewDetail extends HumanReviewSummary {
  snapshot:{case_id:string;document_id:string;claim:string;passage:string;start:number;end:number;body_sha256:string;language:string;
    source:{url:string|null;title:string;publisher:string;author:string|null;published_at:string|null;modified_at:string|null;role:string}}|null;
  snapshot_sha256:string|null;own_judgment:HumanJudgment|null;
  first_pass:{role:string;judgment:HumanJudgment;submitted_at:number}[];
  final:HumanJudgment|null;assignments:Record<string,string>|null;
}
export interface HumanReviewMetrics {
  version:string;tasks:number;states:Record<string,number>;paired:number;relation_agreement:number|null;cohen_kappa:number|null;
  dimension_agreement:Record<string,number>;retained:number;export_ready:boolean;limitations:string[];
  rule_comparison:{directional:number;correct_directional:number;wrong_directional:number;abstained:number;missed_directional:number;directional_on_neutral:number;opposite_directional:number;matrix:{human_relation:string;rule_candidate:string;count:number}[]};
}
export interface HumanReviewAssignment {
  case_id:string;document_id:string;case_version:number;start:number;end:number;language:"en"|"hi"|"mr"|"other";
  reviewer_a:string;reviewer_b:string;adjudicator:string;authorized:boolean;
}
export const humanReviewCapabilities=(token:string)=>caseRequest<{status:"ready"|"migration_required";max_tasks_per_case:number;page_size:number}>("/cases/reviews/capabilities",token);
export const listHumanReviews=(token:string,offset=0,caseId?:string)=>caseRequest<{items:HumanReviewSummary[];next_offset:number|null}>(`/cases/reviews/tasks?offset=${offset}${caseId?'&case_id='+encodeURIComponent(caseId):''}`,token);
export const createHumanReview=(token:string,input:HumanReviewAssignment)=>caseRequest<HumanReviewDetail>("/cases/reviews/tasks",token,"POST",input);
export const readHumanReview=(token:string,id:string)=>caseRequest<HumanReviewDetail>(`/cases/reviews/tasks/${id}`,token);
export const submitHumanReview=(token:string,id:string,snapshot_sha256:string,judgment:HumanJudgment,adjudicate:boolean)=>caseRequest<HumanReviewDetail>(`/cases/reviews/tasks/${id}/${adjudicate?'adjudicate':'first-pass'}`,token,"POST",{snapshot_sha256,judgment});
export const deleteHumanReview=(token:string,id:string)=>caseRequest<{status:string}>(`/cases/reviews/tasks/${id}`,token,"DELETE");
export const humanReviewMetrics=(token:string,caseId:string)=>caseRequest<HumanReviewMetrics>(`/cases/reviews/metrics/${caseId}`,token);
export const exportHumanReviews=(token:string,caseId:string)=>caseRequest<{format:string;status:string;case_id:string;metrics:HumanReviewMetrics;candidates:unknown[]}>(`/cases/reviews/export/${caseId}`,token);

export interface InvestigationBriefInput extends EvidenceQualityInput { role: 'seed' | 'candidate' }
export interface InvestigationBriefReport {
  version: string; mode: 'demo' | 'submitted'; claim: string; anchors: string[];
  method_versions: Record<string,string>; report_sha256: string;
  coverage: {input_records:number;unique_passages:number;normalized_copies:number;prioritized_passages:number;audited_pairs:number;conflicting_parts:number;insufficient_parts:number};
  records: (Omit<EvidenceQualityReport['records'][number], 'observations'> & {
    priority: 'seed' | 'discovered' | 'not_prioritized'; discovery_step:string|null;
    observations: (EvidenceQualityReport['records'][number]['observations'][number] & {role:'seed'|'candidate';exact_sha256:string;submitted_url:string|null})[];
  })[];
  parts: {
    id:string;claim:string;state:InvestigationAgentReport['parts'][number]['state'];
    support_ids:string[];challenge_ids:string[];insufficient_count:number;next_action:string;
    discovery_initial:DiscoveryCoverage;discovery_final:DiscoveryCoverage;discovery_question:string;
    rows:(QualityRow & {relevance_rank:number|null;matched_spans:QualitySpan[]})[];
    opposing_candidates:EvidenceQualityReport['parts'][number]['opposing_candidates'];
  }[];
  discovery_trace:AdaptiveDiscoveryReport['trace']; discovery_stop_reason:string; limitations:string[];
}
export function runInvestigationBrief(input:{mode:'demo'|'submitted';claim?:string;records?:InvestigationBriefInput[];anchors?:string[]}) {
  return requestJson<InvestigationBriefReport>('/analysis/investigation-brief',{
    method:'POST',body:JSON.stringify(input),credentials:'omit',signal:AbortSignal.timeout(30000),
  });
}
