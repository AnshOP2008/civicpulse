// Disaster-response and open-data endpoints: flood replay / what-if, rain pre-alert, "I need help", rumour check,
// personal heat risk, ward heat from satellite, open data.
import { get, post, request } from './client';

type L4 = Partial<Record<'en' | 'hi' | 'te' | 'ur', string>> & { en: string };
type Risk = 'low' | 'medium' | 'high';

export interface ReplayDay {
  date: string; rain_mm: number; discharge_m3s: number; above_flood_level: boolean;
  p24: number; p48: number; p72: number; risk72: Risk;
  factors72: { feature: string; label: L4; direction: 'raises' | 'lowers'; contribution: number }[];
}
export interface FloodReplay {
  event: string; title: L4; district: string; district_name: L4; flood_level_m3s: number;
  warning_threshold_72h: number; high_threshold: number; days: ReplayDay[];
  peak: { date: string; discharge_m3s: number }; first_above_flood_level: string | null;
  first_warning: { date: string; p72: number; days_before_peak: number; days_before_flood_level: number } | null;
  first_high: { date: string; p72: number; days_before_peak: number } | null; source: string; note: string;
}
type Horizons = Record<'24h' | '48h' | '72h', { probability: number; risk: Risk }>;
export interface WhatIf {
  district: string; date: string; scale: { rain: number; flow: number; soil: number };
  baseline: Horizons; scenario: Horizons; inputs: Record<string, number>; baseline_inputs: Record<string, number>;
  flood_level_m3s: number; note: string;
}
export interface Prealert {
  forecast: { available: boolean; date?: string; rain_mm?: number | null; heavy?: boolean; active?: boolean };
  active: boolean; threshold_mm: number; basis: string; total_localities: number;
  weights: { risk: number; open: number }; open_radius_km: number;
  localities: { id: string; name: string; zone: string; risk_level: Risk; risk_score: number;
                open_drainage_1km: number; priority: number; action: L4 }[];
}
export type HelpWho = 'elderly' | 'child' | 'pregnant' | 'disabled' | 'ill' | 'alone' | 'other';
export type HelpNeed = 'rescue' | 'medical' | 'food_water' | 'shelter' | 'power' | 'other';
export type HelpStatus = 'open' | 'helping' | 'safe';
export interface HelpRequest {
  id: string; who: HelpWho[]; needs: HelpNeed[]; people: number; note: string | null; hazard: string;
  status: HelpStatus; place: string | null; ward_id: string | null; lat: number | null; lng: number | null;
  language: string; created_at: string; updated_at: string;
  name?: string | null; phone?: string | null; handled_by?: string | null; staff_note?: string | null; urgency?: number;
}
export interface HelpIn {
  who: HelpWho[]; needs: HelpNeed[]; people: number; note?: string; name?: string; phone?: string;
  lat?: number; lng?: number; place?: string; hazard: 'flood' | 'rain' | 'heat' | 'other'; language: string;
}
export interface RumourResult {
  verdict: 'confirmed' | 'partly' | 'not_confirmed' | 'cannot_check'; hazard: string | null;
  claims: { hazards: string[]; pressure: boolean }; reply: string; lang: string;
  official_feed_checked: boolean; note: string;
}
export type HeatGroup = 'general' | 'outdoor_worker' | 'delivery' | 'elderly' | 'child' | 'pregnant' | 'ill';
export interface HeatRisk {
  available: boolean; error?: string; group: HeatGroup; level: 'low' | 'moderate' | 'high' | 'extreme';
  peak: { time: string; temp_c: number; rh: number; heat_index: number; heat_index_category: string; utci: number; utci_category: string };
  thresholds_utci: Record<'moderate' | 'high' | 'extreme', number>; advice: string[];
  hours: { time: string; temp_c: number; heat_index: number; utci: number }[]; basis: string;
}
export interface WardHeat {
  available: boolean; error?: string; city_median_lst_c: number; ndvi_lst_pearson_r: number; season: string;
  scenes: { id: string; date: string }[]; source: string; source_url: string; method: string; caveat: string;
  wards: { id: string; name: string; zone: string; lst_c: number; ndvi: number; vs_city_c: number; n_scenes: number }[];
}
export interface OpenDataSummary {
  total: number; by_category: Record<string, { total: number; open: number; closed: number }>; licence: string;
  privacy: string; formats: { csv: string; geojson: string; open311: string };
}

export const disasterApi = {
  floodReplay: (signal?: AbortSignal) => get<FloodReplay>('/climate/flood-replay', undefined, signal),
  whatIf: (q: { district?: string; on?: string; rain: number; flow: number; soil: number }, signal?: AbortSignal) =>
    get<WhatIf>('/climate/what-if', q, signal),
  prealert: (signal?: AbortSignal) => get<Prealert>('/climate/rain-prealert', undefined, signal),
  heatRisk: (q: { group: HeatGroup; lang: string; lat?: number; lng?: number }, signal?: AbortSignal) =>
    get<HeatRisk>('/climate/heat-risk', q, signal),
  wardHeat: (signal?: AbortSignal) => get<WardHeat>('/climate/ward-heat', undefined, signal),
  checkMessage: (body: { text: string; lang: string; lat?: number; lng?: number }) =>
    post<RumourResult>('/climate/check-message', body),
  askHelp: (body: HelpIn) => post<HelpRequest & { message: L4 }>('/help', body),
  myHelp: (signal?: AbortSignal) => get<{ items: HelpRequest[] }>('/help/mine', undefined, signal),
  staffHelp: (status?: HelpStatus, signal?: AbortSignal) =>
    get<{ items: HelpRequest[]; counts: Record<HelpStatus, number>; vulnerable_waiting: number; urgency_rule: string }>(
      '/staff/help', status ? { status } : undefined, signal),
  updateHelp: (id: string, body: { status: HelpStatus; staff_note?: string }) =>
    request<HelpRequest>('PATCH', `/staff/help/${encodeURIComponent(id)}`, { body }),
  openData: (signal?: AbortSignal) => get<OpenDataSummary>('/open-data/summary', undefined, signal),
};

export const dk = {
  replay: ['jv', 'climate', 'replay'] as const,
  whatIf: (q: object) => ['jv', 'climate', 'what-if', q] as const,
  prealert: ['jv', 'climate', 'prealert'] as const,
  heatRisk: (q: object) => ['jv', 'climate', 'heat-risk', q] as const,
  wardHeat: ['jv', 'climate', 'ward-heat'] as const,
  myHelp: ['jv', 'help', 'mine'] as const,
  staffHelp: (s?: string) => ['jv', 'help', 'staff', s ?? 'all'] as const,
  openData: ['jv', 'open-data'] as const,
};

/** Pick the user's language from a 4-language record, falling back to English. */
export const pick4 = (r: L4 | undefined | null, lang: string) =>
  r ? ((r as Record<string, string | undefined>)[lang] ?? r.en) : '';
