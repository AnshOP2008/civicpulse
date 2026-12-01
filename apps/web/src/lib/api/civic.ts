// Citizen map, complaint clusters and ward scorecard (services/api/app/routers/civic.py).
import type { DepartmentId, Localized, Status } from '@contracts/types';
import { get } from './client';

export type StatusGroup = 'open' | 'in_progress' | 'resolved';

export interface CivicMapComplaint {
  kind: 'complaint';
  id: string;
  lat: number;
  lng: number;
  category: DepartmentId;
  status: Status;
  status_group: StatusGroup | null;
  title: Localized;
  people: number;
  ward_id: string | null;
  created_at: string;
}
export interface CivicMapPost {
  kind: 'post';
  id: string;
  lat: number;
  lng: number;
  category: DepartmentId;
  status: 'open' | 'in_progress' | 'solved';
  status_group: StatusGroup;
  post_kind: 'flagged' | 'solved' | 'update';
  text: string;
  language: string;
  place: string | null;
  likes: number;
  comments: number;
  created_at: string;
}
export type CivicMapItem = CivicMapComplaint | CivicMapPost;
export interface CivicMapWard {
  ward_id: string;
  name: string;
  zone: string;
  count: number;
  open: number;
}
export interface CivicMap {
  days: number;
  items: CivicMapItem[];
  wards: CivicMapWard[];
  complaints_total: number;
  truncated: boolean;
  jitter_m: number;
}
export interface CivicMapQuery {
  category?: DepartmentId;
  status?: StatusGroup;
  days?: number;
}

export interface ClusterSummary {
  grievance_id: string;
  people: number;
  complaints: number;
  is_primary: boolean;
  radius_m: number;
  window_days: number;
  primary_id?: string;
  member_ids?: string[];
}
export interface OfficerCluster {
  primary_id: string;
  category: DepartmentId;
  ward_id: string;
  title: Localized;
  centroid: { lat: number; lng: number };
  people: number;
  complaints: number;
  member_ids: string[];
  unmerged_ids: string[];
  status: Status;
  incident_id: string | null;
  first_at: string;
  last_at: string;
}

export interface ScoreMetrics {
  total: number;
  open: number;
  resolved: number;
  median_hours: number | null;
  within_sla_pct: number | null;
  reopen_rate_pct: number | null;
  appeal_rate_pct: number | null;
  low_sample: boolean;
}
export type ScoreGrade = 'good' | 'average' | 'attention';
export interface ScoreParts {
  fixed: number;
  on_time: number;
  speed: number;
  stays_fixed: number;
}
/** Metrics plus the 0-100 score (null for fewer than 5 complaints) and its trend against the period before. */
export interface Scored extends ScoreMetrics {
  score: number | null;
  grade: ScoreGrade | null;
  score_parts: ScoreParts | null;
  prev_score: number | null;
  trend: 'up' | 'down' | 'same' | null;
}
export interface ScoreRow extends Scored {
  id: string;
  name: { en: string; hi?: string };
  zone: string | null;
  /** Made-up councillor name (demo data). */
  councillor: string | null;
  top_problems: { department: string; count: number }[];
  oldest_open_days: number | null;
}
export interface CityOfficial {
  role: 'mayor' | 'deputy_mayor' | 'commissioner';
  name: string;
}
export interface CityScore extends Scored {
  id: string;
  name: string;
  body: string;
  officials: CityOfficial[];
}
export type ScoreDays = 30 | 90 | 365;
export interface Scorecard {
  days: ScoreDays;
  by: 'ward' | 'department';
  ward: string | null;
  department: string | null;
  generated_at: string;
  basis: 'app_data_only';
  overall: Scored;
  city: CityScore;
  rows: ScoreRow[];
}
export interface WardScore extends ScoreRow {
  days: ScoreDays;
  months: { month: string; filed: number; fixed: number }[];
}
export interface ScorecardQuery {
  days: ScoreDays;
  by: 'ward' | 'department';
  ward?: string;
  department?: string;
}

const enc = encodeURIComponent;

export const civicApi = {
  map: (q: CivicMapQuery, signal?: AbortSignal) => get<CivicMap>('/public/civic-map', { ...q }, signal),
  scorecard: (q: ScorecardQuery, signal?: AbortSignal) => get<Scorecard>('/public/scorecard', { ...q }, signal),
  wardScore: (id: string, days: ScoreDays, signal?: AbortSignal) =>
    get<WardScore>(`/public/scorecard/wards/${enc(id)}`, { days }, signal),
  cluster: (id: string, signal?: AbortSignal) =>
    get<ClusterSummary>(`/grievances/${enc(id)}/cluster`, undefined, signal),
  officerClusters: (q: { days?: number } = {}, signal?: AbortSignal) =>
    get<OfficerCluster[]>('/officer/clusters', q, signal),
};

export const civicKeys = {
  map: (q: CivicMapQuery) => ['jv', 'public', 'civic-map', q] as const,
  scorecard: (q: ScorecardQuery) => ['jv', 'public', 'scorecard', q] as const,
  wardScore: (id: string, days: number) => ['jv', 'public', 'scorecard', 'ward', id, days] as const,
  cluster: (id: string) => ['jv', 'grievances', 'cluster', id] as const,
  officerClusters: (q: object = {}) => ['jv', 'officer', 'clusters', q] as const,
};
