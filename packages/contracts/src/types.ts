// Shared API contract types (frontend <-> API).
// Keep in sync with services/api/app/schemas.py.

// ===== Primitives =====
export type Lang = 'en' | 'te' | 'hi' | 'ur' | 'ta' | 'kn' | 'ml' | 'mr' | 'bn' | 'gu' | 'other';
export type DeepLang = 'en' | 'hi' | 'te' | 'ur';
export type Role = 'citizen' | 'guest' | 'officer' | 'supervisor' | 'admin';
export type DepartmentId =
  | 'roads' | 'sanitation' | 'water' | 'streetlights' | 'power' | 'drainage'
  | 'traffic' | 'health' | 'education' | 'town_planning' | 'other';
export type Priority = 'critical' | 'high' | 'medium' | 'low';
export type Status =
  | 'registered' | 'needs_review' | 'assigned' | 'in_progress'
  | 'resolved_pending_verification' | 'closed' | 'reopened' | 'rejected' | 'merged';
export type ClosureType = 'citizen_verified' | 'auto_closed_unverified' | 'rejected' | null;
export type LocationSource = 'gps' | 'pin' | 'text' | 'qr';
export type Hazard =
  | 'live_wire' | 'fire' | 'gas_leak' | 'collapse_risk' | 'flooding' | 'open_manhole'
  | 'contaminated_water' | 'sewage_overflow' | 'traffic_danger' | 'disease_risk'
  | 'near_school' | 'near_hospital';
export type Vulnerable = 'children' | 'elderly' | 'disabled' | 'pregnant';
export type Sentiment = 'calm' | 'concerned' | 'frustrated' | 'angry' | 'distressed';
export type ISODate = string; // UTC ISO-8601

export interface Localized { original: string; en: string; lang: Lang }
export interface GeoPoint { lat: number; lng: number }
export interface Location extends GeoPoint {
  address?: string; landmark?: string; ward_id?: string; ward_name?: string; zone?: string;
  source: LocationSource; accuracy_m?: number;
}
export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }
export interface ApiError { error: { code: string; message: string; details?: unknown } }

// ===== Reference data =====
export interface RequiredField { key: string; label_en: string; question: Record<DeepLang, string> }
export interface Department {
  id: DepartmentId; name: Record<DeepLang, string>; agency_en: string;
  icon: string; color: string; sub_departments: string[]; required_fields: RequiredField[];
}
export interface Ward { id: string; name: string; zone: string; centroid: GeoPoint }
export interface EmergencyContact { number: string; label_en: string; label: Record<DeepLang, string> }
export interface Officer {
  id: string; name: string; designation: string; department_id: DepartmentId;
  ward_ids: string[]; office_name: string; office_phone?: string;
  open_cases?: number; overdue_cases?: number;
}
export interface Asset {
  id: string; type: 'streetlight' | 'drain' | 'water_pipe' | 'bin' | 'road_segment' | 'signal';
  label_en: string; ward_id: string; location: GeoPoint;
  open_grievance_ids: string[];
  history: { grievance_id: string; category: DepartmentId; created_at: ISODate; closed_at?: ISODate }[];
}

// ===== Grievance =====
export interface Media {
  id: string; url: string; kind: 'image';
  uploaded_by: 'citizen' | 'officer';
  purpose: 'evidence' | 'resolution_proof' | 'verification' | 'post';
  quality?: { ok: boolean; issue?: 'blurry' | 'dark' | 'too_small' | 'none' };
  ai?: { category?: DepartmentId; severity?: Priority; description_en?: string; matches_text?: boolean };
  geo?: GeoPoint; created_at: ISODate;
}
export interface PriorityFactor { key: string; label_en: string; points: number }
export interface RoutingVote {
  source: 'classifier' | 'rule' | 'human';
  department: DepartmentId; confidence?: number;
}
export interface Routing {
  department: DepartmentId; sub_department?: string; secondary_departments: DepartmentId[];
  confidence: number; votes: RoutingVote[]; explanation_en: string;
  needs_review: boolean; method: 'auto' | 'auto_flagged' | 'human';
}
export interface SLA {
  hours: number; due_at: ISODate; breached: boolean; remaining_minutes: number;
  eta_at?: ISODate; delay_risk: 'low' | 'medium' | 'high'; delay_reason?: Localized;
}
export type TimelineEventType =
  | 'registered' | 'classified' | 'routing_review' | 'assigned' | 'reassigned' | 'status_changed'
  | 'note' | 'message' | 'evidence_added' | 'priority_changed' | 'escalated'
  | 'emergency_flagged' | 'emergency_confirmed' | 'resolution_submitted' | 'ai_verification'
  | 'citizen_verified' | 'citizen_rejected' | 'reopened' | 'appeal_filed' | 'appeal_decided'
  | 'merged' | 'support_added' | 'closed';
export interface TimelineEvent {
  id: string; grievance_id: string; type: TimelineEventType;
  actor_role: Role | 'system' | 'ai'; actor_name?: string;
  message_en: string; message?: Localized; internal: boolean; // internal = officer-only (notes)
  payload?: Record<string, unknown>; created_at: ISODate;
  hash: string; prev_hash: string | null;
}
export interface Appeal {
  id: string; grievance_id: string; reason: Localized;
  status: 'filed' | 'under_review' | 'upheld' | 'dismissed';
  decision_note?: Localized; created_at: ISODate; decided_at?: ISODate;
}
export interface AIVerification {
  verdict: 'verified' | 'suspicious' | 'unclear'; confidence: number; reasons_en: string[];
  checks: { same_location: boolean | null; issue_resolved_visible: boolean | null; duplicate_photo: boolean; distance_m: number | null };
  created_at: ISODate;
}
export interface Grievance {
  id: string;                       // e.g. GRV-2026-000123
  title: Localized; summary_en: string; description: Localized; formal_text: Localized;
  language: Lang; script: 'native' | 'latin' | 'mixed'; is_code_mixed: boolean;
  category: DepartmentId; routing: Routing;
  status: Status; closure_type: ClosureType;
  priority: Priority; priority_score: number; priority_factors: PriorityFactor[];
  is_emergency: boolean; emergency_confirmed: boolean | null;
  hazards: Hazard[]; vulnerable: Vulnerable[]; sentiment: Sentiment; distress_score: number;
  location: Location; asset_id?: string; media: Media[];
  assigned_officer?: Officer; escalation_level: 0 | 1 | 2 | 3; sla: SLA;
  incident_id?: string; support_count: number; related_ids: string[];
  is_anonymous: boolean; is_private: boolean; citizen_display_name?: string;
  rating?: number; feedback_comment?: string; reopen_count: number;
  appeal?: Appeal; ai_verification?: AIVerification;
  created_at: ISODate; updated_at: ISODate; resolved_at?: ISODate; closed_at?: ISODate;
}
export interface Message {
  id: string; grievance_id?: string; session_id?: string;
  sender: 'citizen' | 'bot' | 'officer' | 'system'; sender_name?: string;
  text: Localized; created_at: ISODate;
}
export interface RepairEstimate { item: string; units: number; low: number; high: number; per_unit_low: number; per_unit_high: number; currency: 'INR'; basis: string; source_url: string }
export interface GrievanceDetail extends Grievance { timeline: TimelineEvent[]; messages: Message[]; repair_estimate?: RepairEstimate | null }
export interface Incident {
  id: string; title_en: string; category: DepartmentId; ward_id: string; centroid: GeoPoint;
  grievance_ids: string[]; support_count: number; languages: Lang[]; status: Status; created_at: ISODate;
}

// ===== Chat intake =====
export interface GrievanceDraft {
  draft_id: string; title: Localized; formal_text: Localized; summary_en: string;
  cleaned_original: string; category: DepartmentId; sub_department?: string;
  urgency: Priority; hazards: Hazard[]; location?: Location; media_ids: string[];
  fields: Record<string, string>; missing_fields: string[];
  routing_preview?: Routing & { officer_name?: string; office_name?: string };
  priority_preview?: { score: number; level: Priority; factors: PriorityFactor[]; sla_hours: number };
}
export interface DuplicateMatch {
  grievance_id?: string; incident_id?: string; title: Localized; similarity: number;
  distance_m: number; support_count: number; status: Status; created_at: ISODate; language: Lang;
  /** People in the match's location/time cluster ("N people reported this"); additive. */
  people?: number;
}
export interface EmergencyInfo { matched_terms: string[]; contacts: EmergencyContact[]; message: Localized }
export interface ChatTurnRequest {
  session_id?: string; text?: string; input_mode: 'text' | 'voice';
  lang_hint?: Lang; ui_lang: DeepLang; media_ids?: string[]; location?: Location; asset_id?: string;
  action?: 'confirm' | 'edit' | 'cancel' | 'split_confirm' | 'support_existing' | 'file_new_anyway' | 'continue_after_emergency';
  action_payload?: Record<string, unknown>;
  submit_options?: { is_anonymous?: boolean; is_private?: boolean };
}
export interface ChatTurnResponse {
  session_id: string;
  intent: 'new_complaint' | 'track_status' | 'ask_info' | 'smalltalk' | 'emergency';
  stage: 'collecting' | 'confirming' | 'duplicate_check' | 'submitted' | 'emergency' | 'answered';
  detected_language: Lang; is_code_mixed: boolean;
  reply: Localized; quick_replies: { label: string; value: string }[];
  missing_fields: string[];
  draft?: GrievanceDraft; drafts?: GrievanceDraft[];          // drafts[] when multiple issues
  duplicates?: DuplicateMatch[]; emergency?: EmergencyInfo;
  submitted?: { grievance_id: string; guest_pin?: string }[];
  tracked?: Grievance[];
}

// ===== Notifications & live events =====
export type NotificationType =
  | 'status' | 'message' | 'escalation' | 'community_update' | 'verification_request' | 'alert'
  | 'like' | 'comment' | 'post_status' | 'climate';
export interface Notification {
  id: string; grievance_id?: string | null; post_id?: string | null; link?: string | null;
  type: NotificationType;
  title: Localized; body: Localized; read: boolean; created_at: ISODate;
}
export type NotificationGroup = 'social' | 'climate' | 'complaints';
export interface LiveEvent {
  id: string; audience: string;   // 'user:<uuid>' | 'dept:<id>' | 'role:admin' | 'public'
  kind: 'grievance_created' | 'grievance_updated' | 'notification' | 'alert';
  grievance_id?: string; created_at: ISODate;
}

// ===== Officer =====
export interface OfficerBrief {
  situation: string; evidence: string[]; risks: string[];
  suggested_next_steps: string[]; missing_info: string[];
  similar_resolved: { grievance_id: string; title_en: string; resolution_note: string }[];
  generated_by: 'groq' | 'gemini' | 'fallback'; created_at: ISODate;
}
export type ReplyIntent = 'acknowledge' | 'request_info' | 'schedule_visit' | 'work_started' | 'resolved' | 'delay_update' | 'transfer';
export interface DraftReply { intent: ReplyIntent; draft_en: string; draft_citizen: Localized }

// ===== Admin & analytics =====
export interface KPIs {
  total: number; open: number; resolved: number; overdue: number; critical_open: number;
  avg_resolution_hours: number; avg_first_response_hours: number; sla_compliance_pct: number;
  satisfaction_avg: number; reopened_pct: number; needs_review: number;
  deltas: Partial<Record<'total' | 'open' | 'resolved' | 'overdue' | 'sla_compliance_pct' | 'avg_resolution_hours', number>>;
}
export interface DepartmentPerformance {
  department_id: DepartmentId; total: number; open: number; resolved: number; overdue: number;
  avg_resolution_hours: number; sla_compliance_pct: number; satisfaction_avg: number;
  reopen_rate: number; score: number; rank: number;
}
export interface OfficerWorkload { officer: Officer; open: number; critical: number; overdue: number; resolved_7d: number }
export interface TrendPoint { date: string; created: number; resolved: number; by_category?: Partial<Record<DepartmentId, number>> }
export interface BreakdownRow { key: string; label: string; total: number; open: number; overdue: number; avg_resolution_hours: number }
export interface Alert {
  id: string; kind: 'spike' | 'overdue_critical' | 'repeated_reopen' | 'suspicious_closure' | 'routing_review_backlog' | 'emergency_unconfirmed';
  severity: 'info' | 'warning' | 'critical'; title_en: string; detail_en: string;
  ward_id?: string; category?: DepartmentId; grievance_ids: string[]; languages?: Lang[]; created_at: ISODate;
}
export interface MapPoint {
  id?: string;   // omitted on public endpoints
  lat: number; lng: number; category: DepartmentId; priority: Priority; status: Status; incident_id?: string;
}
export interface AIMetrics {
  model_version: string; trained_at: ISODate; embedding_model: string; n_train: number; n_test: number;
  accuracy: number; macro_f1: number;
  per_language: Partial<Record<Lang | 'code_mixed', { accuracy: number; n: number }>>;
  human_test?: { accuracy: number; n: number; per_language: Partial<Record<Lang | 'code_mixed', { accuracy: number; n: number }>> };
  confusion: { labels: DepartmentId[]; matrix: number[][] };
  live: { auto_routed_pct: number; needs_review_pct: number; avg_pipeline_ms: number };
  history: { model_version: string; accuracy: number; macro_f1: number; trained_at: ISODate; corrections_used: number }[];
}
export interface AuditVerification { grievance_id?: string; events_checked: number; valid: boolean; first_broken_event_id?: string }
export interface InsightSummary { bullets_en: string[]; generated_by: 'groq' | 'gemini' | 'template'; numbers_verified: boolean; created_at: ISODate }
export interface PublicStats {
  total: number; resolved: number; resolution_rate_pct: number; avg_resolution_hours: number;
  by_department: { department_id: DepartmentId; total: number; resolved_pct: number; avg_resolution_hours: number }[];
  by_zone: { zone: string; total: number; resolved_pct: number }[];
  trend: TrendPoint[]; recent_resolved: { title_en: string; category: DepartmentId; zone: string; before_url?: string; after_url?: string; resolved_at: ISODate }[];
}
export interface DemoClock { now: ISODate; offset_minutes: number }


// ===== Community feed =====
export type PostKind = 'flagged' | 'solved' | 'update';
export type PostStatus = 'open' | 'in_progress' | 'solved';
export interface PostAuthor { id: string; name: string; username?: string | null; role: Role }
export interface Post {
  id: string; author: PostAuthor; kind: PostKind; status: PostStatus; category: string;
  text: string; language: string;
  location: { lat?: number | null; lng?: number | null; place?: string | null } | null;
  grievance_id?: string | null; photos: Media[];
  like_count: number; comment_count: number; liked: boolean; is_mine: boolean;
  created_at: ISODate; updated_at: ISODate;
}
export interface PostComment { id: string; post_id: string; author: PostAuthor; text: string; is_mine: boolean; created_at: ISODate }
export interface PostDetail extends Post { comments: PostComment[] }
export interface FeedMeta { categories: string[]; kinds: PostKind[]; statuses: PostStatus[]; max_photos: number }
export interface Progress {
  total_points: number;
  level: { number: number; name: Record<DeepLang, string>; threshold: number; next_threshold: number | null; progress_percent: number };
  badges: { id: string; title: Record<DeepLang, string>; earned: boolean; current: number; target: number }[];
  stats: { posts: number; solved_posts: number; likes_received: number; likes_given: number; comments: number;
           complaints: number; complaints_resolved: number };
  rules: Record<string, { points: number; daily_cap: number | null }>;
  basis: string;
}

// ===== Climate =====
export type Bilingual = Record<DeepLang, string>;
export interface AqiBand { key: string; label: Bilingual; advice: Bilingual }
export interface ClimateWarning {
  kind: 'storm' | 'heavy_rain' | 'wind' | 'heat' | 'heatwave' | 'air'; severity: 'medium' | 'high';
  title: Bilingual; detail: Bilingual; date?: string; from?: string; value?: number; basis: string;
}
export interface Unavailable { available: false; error?: string; reason?: string; source?: string }
export interface ClimateWeather {
  available: true; source: string; retrieved_at: string; stale?: boolean;
  current: { temperature_c: number | null; feels_like_c: number | null; humidity_pct: number | null;
             precipitation_mm: number | null; wind_kmh: number | null; gust_kmh: number | null;
             wind_dir_deg: number | null; is_day: number | null; weather_code: number | null; weather: Bilingual; time: string };
  daily: { date: string; rain_mm: number | null; rain_chance: number | null; t_max: number | null; t_min: number | null;
           gust_max: number | null; weather_code: number | null; weather: Bilingual; uv_max: number | null }[];
  hourly: { time: string; temperature_c: number | null; rain_chance: number | null; rain_mm: number | null;
            weather_code: number | null; gust_kmh: number | null }[];
  rain_history: { date: string; rain_mm: number | null }[];
  rain_last_30d_mm: number | null; rain_next_7d_mm: number | null;
}
export interface ClimateAir {
  available: true; source: string; retrieved_at: string; stale?: boolean; basis: string;
  current: { us_aqi: number | null; pm2_5: number | null; pm10: number | null; no2: number | null; o3: number | null;
             co: number | null; so2: number | null; band: AqiBand | null; time: string };
  forecast: { time: string; us_aqi: number | null; pm2_5: number | null; pm10: number | null }[];
  next_24h_max: number | null; next_24h_band: AqiBand | null;
}
export interface ClimateRiver {
  available: true; source: string; retrieved_at: string; basis: string;
  series: { date: string; discharge: number | null; mean: number | null; max: number | null }[];
}
export interface AqiModelForecast {
  available: boolean; reason?: string; model_version?: string; issued_from?: string; nearest_city?: string;
  test_period?: string;
  horizons?: { hours: number; us_aqi: number; time: string; band: AqiBand | null; model: 'lightgbm' | 'gru';
               test_mae: number; persistence_mae: number;
               station_corrected?: { us_aqi: number; band: AqiBand | null; test_mae_vs_station: number; uncorrected_test_mae_vs_station: number; test_period: string } | null }[];
}
export interface ClimateSummary {
  location: { lat: number; lng: number; label: string | null }; generated_at: string;
  weather: ClimateWeather | Unavailable; air: ClimateAir | Unavailable; river: ClimateRiver | Unavailable;
  warnings: ClimateWarning[]; aqi_model: AqiModelForecast;
  heat?: HeatOutlook | Unavailable; rain_outlook?: RainOutlook;
}
export type HeatLevel = 'heatwave' | 'severe';
export interface HeatOutlook {
  available: true; level: HeatLevel | null; level_label: Bilingual | null; normals_apply: boolean;
  days: { date: string; t_max: number | null; normal: number | null; departure: number | null; level: HeatLevel | null }[];
  safety: Record<'en' | 'hi', string[]>; criteria: string; normals_basis: string;
}
export interface RainEvent {
  date: string; rain_mm: number | null; peak_hour: string | null; peak_hourly_mm: number | null;
  reason: 'heavy_day' | 'intense_hour';
}
export interface RainOutlook {
  available: boolean; heavy_rain_expected: boolean; event?: RainEvent | null;
  thresholds?: { heavy_day_mm: number; intense_hourly_mm: number };
  location?: { lat: number; lng: number; label: string | null };
}
export interface WaterloggingLocality {
  id: string; name: string; zone: string; lat: number; lng: number; level: 'high' | 'medium' | 'low';
  score: number; static_index: number; reports_12m: number; named_in_2019_list: boolean;
  factors: { elevation_m: number; relative_low_1km_m: number; relative_low_3km_m: number; upstream_cells: number;
             heavy_rain_days_per_yr: number };
  components: Record<string, number>;
}
export interface WaterloggingIndex {
  kind: 'risk_index'; built_at: string; static_weights: Record<string, number>; score_weights: Record<string, number>;
  report_radius_km: number; listed_source_url: string;
  inputs: { elevation_source_url: string; rain_source_url: string; grid_step_deg: number; rain_period: string; distinct_era5_cells: number };
  validation: { n_named: number; n_not_named: number; auc_index: number; auc_index_95ci_bootstrap: [number, number];
                auc_by_feature: Record<string, number>; named_share_by_level: Record<string, string>; caveat: string; source_url: string };
  thresholds: { heavy_day_mm: number; intense_hourly_mm: number; near_hotspot_km: number };
  localities: WaterloggingLocality[];
}
export type RainImpactCategory = 'drainage' | 'water' | 'roads' | 'power';
export interface RainImpact {
  available: boolean; error?: string; threshold_mm: number; radius_km: number; basis: string;
  rain_48h_mm?: number; rained?: boolean; rain_started?: string | null; total?: number;
  counts?: Record<RainImpactCategory, number>;
  complaints?: { id: string; category: RainImpactCategory; status: string; title: Record<string, string>;
                 place: string | null; distance_km: number; created_at: string }[];
  location: { lat: number; lng: number; label: string | null };
}
export interface FloodFactor { feature: string; label: Bilingual; direction: 'raises' | 'lowers'; contribution: number }
export interface FloodHorizon { probability: number; risk: 'low' | 'medium' | 'high'; factors: FloodFactor[] }
export interface FloodDistrict {
  id: string; name: Bilingual; lat: number; lng: number; threshold_m3s: number; retrieved_at: string;
  available: boolean; error?: string; as_of?: string; inputs?: Record<string, number>;
  above_threshold_today?: boolean; horizons?: Record<'24h' | '48h' | '72h', FloodHorizon>;
}
export interface FloodForecast {
  generated_at: string; districts: FloodDistrict[];
  model: { name: string; trained: string; tested: string; event_definition: string; risk_bands: Record<string, string> };
  limitations: string[];
}
export interface DroughtDistrict {
  id: string; name: Bilingual; available: boolean; error?: string; rain_30d_mm?: number; rain_90d_mm?: number;
  spi_1?: number | null; spi_3?: number | null; soil_moisture_z?: number | null;
  class?: 'Normal' | 'Moderate' | 'Severe'; class_label?: Bilingual; retrieved_at: string;
}
export interface DroughtStatus { generated_at: string; districts: DroughtDistrict[]; method: string; limitations: string[] }
export interface OfficialAlert {
  id: string; agency: string; sender_name: string; issued_at: string; message_type: string; event: string;
  severity: string; urgency: string; certainty: string; effective_at: string; expires_at: string;
  headline: string; description: string; instruction: string; areas: string[]; validity: string;
  location_match: string; superseded_by: string[]; relevant: boolean; active: boolean; source: string;
}
export interface OfficialAlerts {
  available: boolean; source: string; feed: string; retrieved_at: string; alerts: OfficialAlert[];
  coverage: string; notice: string; error?: string;
}
