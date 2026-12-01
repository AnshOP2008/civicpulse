// Disaster tools on the Climate page: "I need help", "Is this true?" (rumour check), my heat risk, ward heat from
// satellite, the July 2022 flood replay, the advanced what-if, and WhatsApp-ready sharing of any alert.
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { LifeBuoy, MessageCircleQuestion, Pause, Play, Satellite, Share2, SlidersHorizontal, Sun, Waves } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/design/ui/dialog';
import { Input } from '@/design/ui/input';
import { Slider } from '@/design/ui/slider';
import { Textarea } from '@/design/ui/textarea';
import { ErrorState, Skeleton } from '@/design/components';
import { errorMessage } from '@/lib/api/client';
import {
  disasterApi,
  dk,
  pick4,
  type HeatGroup,
  type HelpIn,
  type HelpNeed,
  type HelpWho,
  type RumourResult,
} from '@/lib/api/disaster';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { Section, Unavailable } from './Section';

const lang4 = (l: string) => (['en', 'hi', 'te', 'ur'].includes(l) ? l : 'en');

// ---------------------------------------------------------------- WhatsApp share (wa.me link, no API)
export function whatsappUrl(text: string) {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

/** One-tap WhatsApp share of an alert: title, details, what to do now, and where it came from. */
export function ShareAlert({ title, detail, kind, className }: { title: string; detail?: string; kind: string; className?: string }) {
  const { t } = useTranslation('citizen');
  const steps = t(`dz.wa_steps.${kind}`, { returnObjects: true, defaultValue: [] }) as string[];
  const text = [
    `⚠️ *${title}*`,
    detail ?? '',
    steps.length ? `\n*${t('dz.wa_what_to_do')}*\n${steps.map((s) => `• ${s}`).join('\n')}` : '',
    `\n${t('dz.wa_footer', { link: `${window.location.origin}/app/climate` })}`,
  ]
    .filter(Boolean)
    .join('\n');
  return (
    <Button asChild variant="outline" size="sm" className={cn('touch-target', className)}>
      <a href={whatsappUrl(text)} target="_blank" rel="noopener noreferrer" data-testid="share-alert-whatsapp">
        <Share2 className="size-4" aria-hidden />
        {t('share.whatsapp')}
        <span className="sr-only"> {t('share.new_tab')}</span>
      </a>
    </Button>
  );
}

// ---------------------------------------------------------------- I need help
const WHO: HelpWho[] = ['elderly', 'child', 'pregnant', 'disabled', 'ill', 'alone', 'other'];
const NEEDS: HelpNeed[] = ['rescue', 'medical', 'food_water', 'shelter', 'power', 'other'];

function Chips<T extends string>({ items, value, onChange, label, prefix }: {
  items: T[]; value: T[]; onChange: (v: T[]) => void; label: string; prefix: string;
}) {
  const { t } = useTranslation('citizen');
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {items.map((k) => {
          const on = value.includes(k);
          return (
            <button
              key={k}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(on ? value.filter((x) => x !== k) : [...value, k])}
              className={cn('touch-target rounded-full border px-3 py-1.5 text-sm', on ? 'bg-primary text-primary-foreground border-primary' : 'bg-surface-2')}
            >
              {t(`${prefix}.${k}`)}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

export function HelpButton({ hazard = 'other', className }: { hazard?: HelpIn['hazard']; className?: string }) {
  const { t, i18n } = useTranslation('citizen');
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [who, setWho] = useState<HelpWho[]>([]);
  const [needs, setNeeds] = useState<HelpNeed[]>([]);
  const [people, setPeople] = useState(1);
  const [place, setPlace] = useState('');
  const [note, setNote] = useState('');
  const [phone, setPhone] = useState('');
  const [gps, setGps] = useState<{ lat: number; lng: number } | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const send = useMutation({
    mutationFn: () =>
      disasterApi.askHelp({
        who, needs, people, hazard, language: lang4(i18n.language),
        place: place || undefined, note: note || undefined, phone: phone || undefined, ...(gps ?? {}),
      }),
    onSuccess: (r) => {
      setDone(pick4(r.message, i18n.language));
      qc.invalidateQueries({ queryKey: dk.myHelp });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const locate = () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => setGps({ lat: +p.coords.latitude.toFixed(5), lng: +p.coords.longitude.toFixed(5) }),
      () => toast.error(t('feed.no_gps')),
      { timeout: 10_000 },
    );
  const reset = () => { setWho([]); setNeeds([]); setPeople(1); setPlace(''); setNote(''); setPhone(''); setGps(null); setDone(null); };
  return (
    <>
      <Button variant="destructive" className={cn('touch-target rounded-full', className)} onClick={() => { reset(); setOpen(true); }} data-testid="need-help">
        <LifeBuoy className="size-4" aria-hidden />
        {t('dz.need_help')}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{t('dz.need_help')}</DialogTitle>
            <DialogDescription>{t('dz.help_intro')}</DialogDescription>
          </DialogHeader>
          {done ? (
            <div className="space-y-3" data-testid="help-sent">
              <p className="bg-success/10 text-success rounded-[var(--radius-lg)] p-3 text-sm font-medium">{done}</p>
              <Button className="w-full" onClick={() => setOpen(false)}>{t('dz.close')}</Button>
            </div>
          ) : (
            <form
              className="space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                if (!gps && !place.trim()) return toast.error(t('dz.help_need_place'));
                send.mutate();
              }}
            >
              <Chips label={t('dz.who_label')} items={WHO} value={who} onChange={setWho} prefix="dz.who" />
              <Chips label={t('dz.needs_label')} items={NEEDS} value={needs} onChange={setNeeds} prefix="dz.needs" />
              <label className="block space-y-1 text-sm">
                <span className="font-medium">{t('dz.people')}</span>
                <Input type="number" min={1} max={50} value={people} onChange={(e) => setPeople(Math.max(1, Math.min(50, +e.target.value || 1)))} className="w-28" />
              </label>
              <div className="space-y-1.5">
                <span className="text-sm font-medium">{t('dz.where')}</span>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={locate}>
                    {gps ? t('dz.location_added') : t('dz.share_location')}
                  </Button>
                </div>
                <Input value={place} onChange={(e) => setPlace(e.target.value)} placeholder={t('dz.place_ph')} maxLength={160} />
              </div>
              <label className="block space-y-1 text-sm">
                <span className="font-medium">{t('dz.phone')}</span>
                <Input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" maxLength={20} placeholder="+91" />
                <span className="text-muted-foreground text-xs">{t('dz.phone_note')}</span>
              </label>
              <label className="block space-y-1 text-sm">
                <span className="font-medium">{t('dz.note')}</span>
                <Textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={2} />
              </label>
              <p className="text-danger text-xs font-medium">{t('dz.call_112')}</p>
              <Button type="submit" variant="destructive" className="w-full" disabled={send.isPending} data-testid="help-submit">
                {t('dz.send_help')}
              </Button>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

// ---------------------------------------------------------------- Is this true? (rumour check)
const VERDICT_TONE: Record<RumourResult['verdict'], string> = {
  confirmed: 'bg-danger/12 text-danger border-danger/40',
  partly: 'bg-warning/15 text-warning border-warning/40',
  not_confirmed: 'bg-success/10 text-success border-success/40',
  cannot_check: 'bg-surface-2 border-border',
};

export function RumourCheck({ lat, lng }: { lat?: number; lng?: number }) {
  const { t, i18n } = useTranslation('citizen');
  const [text, setText] = useState('');
  const check = useMutation({
    mutationFn: () => disasterApi.checkMessage({ text, lang: lang4(i18n.language), lat, lng }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const r = check.data;
  return (
    <Section id="rumour" title={t('dz.rumour_title')} icon={MessageCircleQuestion} info={<p>{t('dz.rumour_info')}</p>}>
      <p className="text-muted-foreground text-sm">{t('dz.rumour_intro')}</p>
      <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 3) check.mutate(); }}>
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={2000} placeholder={t('dz.rumour_ph')} aria-label={t('dz.rumour_title')} data-testid="rumour-text" />
        <Button type="submit" disabled={check.isPending || text.trim().length < 3} data-testid="rumour-check">{t('dz.rumour_check')}</Button>
      </form>
      {r && (
        <div className={cn('space-y-1 rounded-[var(--radius-lg)] border p-3 text-sm', VERDICT_TONE[r.verdict])} data-testid="rumour-verdict" role="status">
          <p className="font-semibold">{t(`dz.verdict.${r.verdict}`)}</p>
          <p className="text-foreground">{r.reply}</p>
        </div>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------- my heat risk
const GROUPS: HeatGroup[] = ['general', 'delivery', 'outdoor_worker', 'elderly', 'child', 'pregnant', 'ill'];
const HEAT_TONE = { low: 'bg-success/12 text-success', moderate: 'bg-warning/15 text-warning', high: 'bg-prio-high/15 text-prio-high', extreme: 'bg-danger/15 text-danger' };

export function HeatRiskSection({ lat, lng }: { lat?: number; lng?: number }) {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const [group, setGroup] = useState<HeatGroup>('general');
  const q = { group, lang: lang4(i18n.language), lat, lng };
  const r = useQuery({ queryKey: dk.heatRisk(q), queryFn: ({ signal }) => disasterApi.heatRisk(q, signal), staleTime: 900_000 });
  return (
    <Section id="heat-risk" title={t('dz.heat_title')} icon={Sun} info={<p>{t('dz.heat_info')}</p>}>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t('dz.heat_who')}>
        {GROUPS.map((g) => (
          <button key={g} type="button" role="radio" aria-checked={group === g} onClick={() => setGroup(g)}
            className={cn('touch-target rounded-full border px-3 py-1.5 text-sm', group === g ? 'bg-primary text-primary-foreground border-primary' : 'bg-surface-2')}>
            {t(`dz.group.${g}`)}
          </button>
        ))}
      </div>
      {r.isPending ? <Skeleton className="h-28" /> : r.isError ? <ErrorState error={r.error} onRetry={() => r.refetch()} /> : !r.data.available ? <Unavailable text={r.data.error} /> : (
        <div className="space-y-2" data-testid="heat-risk">
          <p className={cn('inline-flex rounded-full px-3 py-1 text-sm font-semibold', HEAT_TONE[r.data.level])}>{t(`dz.heat_level.${r.data.level}`)}</p>
          <p className="text-sm">
            {t('dz.heat_peak', { time: fmt.dateTime(r.data.peak.time), temp: r.data.peak.temp_c.toFixed(0), hi: r.data.peak.heat_index.toFixed(0), utci: r.data.peak.utci.toFixed(0) })}
          </p>
          <ul className="list-disc space-y-1 ps-5 text-sm">{r.data.advice.map((a) => <li key={a}>{a}</li>)}</ul>
          <ShareAlert
            kind="none"
            title={`${t('dz.heat_title')} · ${t(`dz.group.${group}`)}: ${t(`dz.heat_level.${r.data.level}`)}`}
            detail={[
              t('dz.heat_peak', { time: fmt.dateTime(r.data.peak.time), temp: r.data.peak.temp_c.toFixed(0), hi: r.data.peak.heat_index.toFixed(0), utci: r.data.peak.utci.toFixed(0) }),
              ...r.data.advice.map((a) => `• ${a}`),
            ].join('\n')}
          />
        </div>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------- ward heat from satellite
export function WardHeatSection() {
  const { t } = useTranslation('citizen');
  const q = useQuery({ queryKey: dk.wardHeat, queryFn: ({ signal }) => disasterApi.wardHeat(signal), staleTime: Infinity });
  return (
    <Section id="ward-heat" title={t('dz.lst_title')} icon={Satellite} source={q.data?.available ? q.data.source_url : undefined}
      info={q.data?.available ? <p>{q.data.method} {q.data.caveat}</p> : undefined}>
      {q.isPending ? <Skeleton className="h-40" /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data.available ? <Unavailable text={q.data.error} /> : (() => {
        const d = q.data;
        const max = Math.max(...d.wards.map((w) => Math.abs(w.vs_city_c)), 0.1);
        return (
          <>
            <p className="text-sm">{t('dz.lst_intro', { n: d.scenes.length, c: d.city_median_lst_c.toFixed(1), r: d.ndvi_lst_pearson_r.toFixed(2) })}</p>
            <ol className="space-y-1" data-testid="ward-heat">
              {d.wards.map((w) => (
                <li key={w.id} className="grid grid-cols-[minmax(6rem,9rem)_1fr_4rem] items-center gap-2 text-sm">
                  <span className="truncate" title={`${w.name} · ${w.zone}`}>{w.name}</span>
                  <span className="relative h-3" aria-hidden>
                    <span className="bg-border absolute inset-y-0 start-1/2 w-px" />
                    <span
                      className={cn('absolute inset-y-0 rounded-[2px]', w.vs_city_c >= 0 ? 'bg-danger start-1/2' : 'bg-signal end-1/2')}
                      style={{ width: `${(Math.abs(w.vs_city_c) / max) * 50}%` }}
                    />
                  </span>
                  <span className="tabular text-end">{`${w.vs_city_c > 0 ? '+' : ''}${w.vs_city_c.toFixed(1)}°`}</span>
                </li>
              ))}
            </ol>
            <p className="text-muted-foreground text-xs">{t('dz.lst_legend')}</p>
          </>
        );
      })()}
    </Section>
  );
}

// ---------------------------------------------------------------- flood replay (July 2022) + advanced what-if
export function FloodReplaySection() {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const q = useQuery({ queryKey: dk.replay, queryFn: ({ signal }) => disasterApi.floodReplay(signal), staleTime: Infinity });
  const [i, setI] = useState(0);
  const [playing, setPlaying] = useState(false);
  const n = q.data?.days.length ?? 0;
  useEffect(() => {
    if (!playing || !n) return;
    const id = window.setInterval(() => setI((x) => (x + 1 >= n ? (setPlaying(false), x) : x + 1)), 700);
    return () => window.clearInterval(id);
  }, [playing, n]);
  const data = useMemo(() => (q.data?.days ?? []).map((d, k) => ({ ...d, p72pct: k <= i ? Math.round(d.p72 * 100) : null, flow: k <= i ? d.discharge_m3s : null })), [q.data, i]);
  return (
    <Section id="flood-replay" title={t('dz.replay_title')} icon={Waves} info={q.data ? <p>{q.data.note}</p> : undefined}>
      {q.isPending ? <Skeleton className="h-64" /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (() => {
        const d = q.data;
        const day = d.days[i];
        return (
          <>
            <p className="text-sm font-medium">{pick4(d.title, i18n.language)}</p>
            {d.first_warning && (
              <p className="bg-success/10 text-success rounded-[var(--radius-lg)] p-3 text-sm font-medium" data-testid="replay-lead">
                {t('dz.replay_lead', { date: fmt.date(d.first_warning.date), p: Math.round(d.first_warning.p72 * 100), before: d.first_warning.days_before_flood_level, peak: d.first_warning.days_before_peak, peakDate: fmt.date(d.peak.date) })}
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={() => { if (i >= n - 1) setI(0); setPlaying((p) => !p); }} data-testid="replay-play">
                {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />}
                {playing ? t('dz.pause') : t('dz.play')}
              </Button>
              <span className="text-sm tabular">{fmt.date(day.date)}</span>
            </div>
            <Slider min={0} max={n - 1} step={1} value={[i]} onValueChange={(v) => { setPlaying(false); setI(v[0]); }} thumbProps={{ 'aria-label': t('dz.replay_day') }} />
            <div className="grid grid-cols-3 gap-2 text-center text-sm">
              <div className="bg-surface-2 rounded-[var(--radius-lg)] p-2"><p className="text-muted-foreground text-xs">{t('dz.replay_rain')}</p><p className="tabular font-semibold">{`${day.rain_mm} mm`}</p></div>
              <div className="bg-surface-2 rounded-[var(--radius-lg)] p-2"><p className="text-muted-foreground text-xs">{t('dz.replay_flow')}</p><p className={cn('tabular font-semibold', day.above_flood_level && 'text-danger')}>{day.discharge_m3s}</p></div>
              <div className="bg-surface-2 rounded-[var(--radius-lg)] p-2"><p className="text-muted-foreground text-xs">{t('dz.replay_p72')}</p><p className="tabular font-semibold">{Math.round(day.p72 * 100)}%</p></div>
            </div>
            <div className="h-48" role="img" aria-label={t('dz.replay_chart')}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
                  <CartesianGrid stroke="var(--border)" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(v: string) => v.slice(8, 10)} tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} width={44} unit="%" />
                  <Tooltip formatter={(v) => [`${v}%`, t('dz.replay_p72')]} labelFormatter={(l) => fmt.date(String(l))}
                    contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, color: 'var(--text)' }} />
                  <ReferenceLine y={Math.round(d.warning_threshold_72h * 100)} stroke="var(--warning)" strokeDasharray="4 4" />
                  {d.first_above_flood_level && <ReferenceLine x={d.first_above_flood_level} stroke="var(--danger)" />}
                  <Line type="monotone" dataKey="p72pct" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="text-muted-foreground text-xs">{t('dz.replay_legend', { t: Math.round(d.warning_threshold_72h * 100) })}</p>
            {day.factors72.length > 0 && (
              <p className="text-xs">{t('dz.replay_why')}: {day.factors72.map((f) => `${pick4(f.label, i18n.language)} (${f.direction === 'raises' ? '↑' : '↓'})`).join(', ')}</p>
            )}
          </>
        );
      })()}
      <WhatIfAdvanced />
    </Section>
  );
}

function WhatIfAdvanced() {
  const { t } = useTranslation('citizen');
  const [open, setOpen] = useState(false);
  const [s, setS] = useState({ rain: 1, flow: 1, soil: 1 });
  const [debounced, setDebounced] = useState(s);
  useEffect(() => { const id = window.setTimeout(() => setDebounced(s), 250); return () => window.clearTimeout(id); }, [s]);
  const q = useQuery({ queryKey: dk.whatIf(debounced), queryFn: ({ signal }) => disasterApi.whatIf(debounced, signal), enabled: open, staleTime: Infinity });
  const row = (k: 'rain' | 'flow' | 'soil', min: number, max: number, step: number) => (
    <label className="block space-y-1 text-sm">
      <span className="flex justify-between"><span>{t(`dz.wi_${k}`)}</span><span className="tabular">×{s[k].toFixed(1)}</span></span>
      <Slider min={min} max={max} step={step} value={[s[k]]} onValueChange={(v) => setS((x) => ({ ...x, [k]: v[0] }))} thumbProps={{ 'aria-label': t(`dz.wi_${k}`) }} />
    </label>
  );
  return (
    <details className="bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid="what-if">
      <summary className="inline-flex cursor-pointer items-center gap-2 font-medium"><SlidersHorizontal className="size-4" aria-hidden />{t('dz.wi_title')}</summary>
      <div className="mt-3 space-y-3">
        <p className="text-muted-foreground text-xs">{t('dz.wi_intro')}</p>
        {row('rain', 0, 5, 0.1)}
        {row('flow', 0, 10, 0.1)}
        {row('soil', 0.5, 1.5, 0.05)}
        {q.data && (
          <ul className="grid grid-cols-3 gap-2 text-center">
            {(['24h', '48h', '72h'] as const).map((h) => (
              <li key={h} className="bg-surface rounded-[var(--radius-lg)] p-2">
                <p className="text-muted-foreground text-xs">{t(`climate.day_${h.slice(0, 2)}`)}</p>
                <p className="tabular font-semibold">{(q.data.scenario[h].probability * 100).toFixed(0)}%</p>
                <p className="text-muted-foreground text-xs">{t('dz.wi_was', { p: (q.data.baseline[h].probability * 100).toFixed(0) })}</p>
              </li>
            ))}
          </ul>
        )}
        <Button variant="ghost" size="sm" onClick={() => setS({ rain: 1, flow: 1, soil: 1 })}>{t('dz.wi_reset')}</Button>
        <p className="text-muted-foreground text-xs">{t('dz.wi_note')}</p>
      </div>
    </details>
  );
}

