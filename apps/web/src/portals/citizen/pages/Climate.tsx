// Climate: conditions where you live (weather, air quality with health advice, rain), forecast-based warnings,
// our flood model for four Godavari-basin districts (with "why"), the drought monitor, and official NDMA alerts.
// Every block shows its source; when a provider fails the block says so instead of showing numbers.
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  CloudRain,
  Droplets,
  ExternalLink,
  Info,
  LocateFixed,
  ShieldAlert,
  Thermometer,
  Waves,
  Wind,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { toast } from 'sonner';
import type { AqiBand, ClimateSummary, FloodDistrict } from '@contracts/types';
import { Button } from '@/design/ui/button';
import { ErrorState, PageTransition, Skeleton } from '@/design/components';
import { api, qk } from '@/lib/api/endpoints';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { pickRecord } from '@/lib/localized';
import { cn } from '@/lib/utils';

const AQI_TONE: Record<string, string> = {
  good: 'bg-success/12 text-success',
  moderate: 'bg-warning/15 text-warning',
  sensitive: 'bg-prio-high/15 text-prio-high',
  unhealthy: 'bg-danger/12 text-danger',
  very_unhealthy: 'bg-danger/20 text-danger',
  hazardous: 'bg-danger/30 text-danger',
};
const RISK_TONE = { low: 'bg-success/12 text-success', medium: 'bg-warning/15 text-warning', high: 'bg-danger/12 text-danger' };

function Section({ id, title, icon: Icon, source, children, className }: {
  id?: string; title: string; icon: typeof Info; source?: string; children: ReactNode; className?: string;
}) {
  const { t } = useTranslation('citizen');
  return (
    <section id={id} className={cn('bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4 md:p-5', className)}>
      <header className="flex items-center justify-between gap-2">
        <h2 className="font-display inline-flex items-center gap-2 text-lg font-semibold">
          <Icon className="text-primary size-5" aria-hidden />
          {title}
        </h2>
        {source && (
          <a href={source} target="_blank" rel="noreferrer" className="text-muted-foreground inline-flex items-center gap-1 text-xs hover:underline">
            {t('climate.source')}
            <ExternalLink className="size-3" aria-hidden />
          </a>
        )}
      </header>
      {children}
    </section>
  );
}

function Unavailable({ text }: { text?: string }) {
  const { t } = useTranslation('citizen');
  return (
    <p className="text-muted-foreground bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm" role="status">
      {text || t('climate.unavailable')}
    </p>
  );
}

function BandChip({ band }: { band: AqiBand | null | undefined }) {
  const { i18n } = useTranslation();
  if (!band) return null;
  return (
    <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-semibold', AQI_TONE[band.key])}>{pickRecord(band.label, i18n.language)}</span>
  );
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="bg-surface-2 rounded-[var(--radius-lg)] px-3 py-2">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="tabular font-semibold">{value}</p>
    </div>
  );
}

const fmtNum = (v: number | null | undefined, unit = '', digits = 0) => (v == null ? '—' : `${v.toFixed(digits)}${unit}`);

function Weather({ s }: { s: ClimateSummary }) {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const w = s.weather;
  if (!w.available) return <Section title={t('climate.weather')} icon={Thermometer}><Unavailable text={w.error} /></Section>;
  const c = w.current;
  return (
    <Section title={t('climate.weather')} icon={Thermometer} source={w.source}>
      <div className="flex flex-wrap items-end gap-4">
        <p className="font-display text-5xl font-semibold tabular">{fmtNum(c.temperature_c, '°')}</p>
        <div>
          <p className="font-medium">{pickRecord(c.weather, i18n.language)}</p>
          <p className="text-muted-foreground text-sm">{t('climate.feels_like', { v: fmtNum(c.feels_like_c, '°') })}</p>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Stat label={t('climate.humidity')} value={fmtNum(c.humidity_pct, '%')} />
        <Stat label={t('climate.wind')} value={fmtNum(c.wind_kmh, ' km/h')} />
        <Stat label={t('climate.gusts')} value={fmtNum(c.gust_kmh, ' km/h')} />
        <Stat label={t('climate.rain_now')} value={fmtNum(c.precipitation_mm, ' mm', 1)} />
      </div>
      <ol className="grid grid-cols-4 gap-2 sm:grid-cols-7" aria-label={t('climate.week')}>
        {w.daily.map((d) => (
          <li key={d.date} className="bg-surface-2 rounded-[var(--radius-lg)] p-2 text-center text-xs">
            <p className="font-semibold">{fmt.weekday(d.date)}</p>
            <p className="text-muted-foreground truncate" title={pickRecord(d.weather, i18n.language)}>
              {pickRecord(d.weather, i18n.language)}
            </p>
            <p className="tabular">
              {fmtNum(d.t_max, '°')} / {fmtNum(d.t_min, '°')}
            </p>
            <p className="text-signal tabular">{fmtNum(d.rain_mm, ' mm', 1)}</p>
          </li>
        ))}
      </ol>
      <p className="text-muted-foreground text-xs">{t('climate.updated', { time: fmt.time(w.retrieved_at) })}</p>
    </Section>
  );
}

function Air({ s }: { s: ClimateSummary }) {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const a = s.air;
  if (!a.available) return <Section title={t('climate.air')} icon={Wind}><Unavailable text={a.error} /></Section>;
  const c = a.current;
  const data = a.forecast.filter((_, i) => i % 2 === 0).map((x) => ({ time: x.time, aqi: x.us_aqi }));
  const model = s.aqi_model;
  return (
    <Section id="air" title={t('climate.air')} icon={Wind} source={a.source}>
      <div className="flex flex-wrap items-center gap-4">
        <div>
          <p className="text-muted-foreground text-xs">US AQI</p>
          <p className="font-display text-5xl font-semibold tabular" data-testid="aqi-now">{c.us_aqi ?? '—'}</p>
        </div>
        <div className="min-w-0 flex-1 space-y-1">
          <BandChip band={c.band} />
          {c.band && <p className="text-sm">{pickRecord(c.band.advice, i18n.language)}</p>}
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
        <Stat label="PM2.5" value={fmtNum(c.pm2_5, '', 1)} />
        <Stat label="PM10" value={fmtNum(c.pm10, '', 1)} />
        <Stat label="NO₂" value={fmtNum(c.no2, '', 1)} />
        <Stat label="O₃" value={fmtNum(c.o3, '', 1)} />
        <Stat label="SO₂" value={fmtNum(c.so2, '', 1)} />
        <Stat label="CO" value={fmtNum(c.co, '', 0)} />
      </div>
      <p className="text-muted-foreground text-xs">{t('climate.units_ugm3')}</p>
      <div>
        <p className="mb-1 text-sm font-medium">{t('climate.aqi_forecast')}</p>
        <div className="h-44" role="img" aria-label={t('climate.aqi_forecast')}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="0" vertical={false} />
              <XAxis dataKey="time" tickFormatter={(v: string) => `${v.slice(8, 10)} ${v.slice(11, 13)}h`} tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} interval={5} />
              <YAxis tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} width={44} />
              <Tooltip
                formatter={(v) => [String(v), 'US AQI']}
                labelFormatter={(l) => fmt.dateTime(String(l))}
                contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, color: 'var(--text)' }}
              />
              <Line type="monotone" dataKey="aqi" stroke="var(--accent)" strokeWidth={2} dot={false} activeDot={{ r: 5 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="text-muted-foreground text-xs">{a.basis}</p>
      </div>
      <div className="bg-surface-2 space-y-1 rounded-[var(--radius-lg)] p-3 text-sm" data-testid="aqi-model">
        <p className="font-medium">{t('climate.our_model')}</p>
        {model.available && model.horizons ? (
          <>
            <ul className="grid gap-2 sm:grid-cols-3">
              {model.horizons.map((h) => (
                <li key={h.hours} className="bg-surface rounded-[var(--radius-lg)] p-2">
                  <p className="text-muted-foreground text-xs">{t('climate.in_hours', { h: h.hours })}</p>
                  <p className="flex items-center gap-2">
                    <span className="tabular text-lg font-semibold">{Math.round(h.us_aqi)}</span>
                    <BandChip band={h.band} />
                  </p>
                  <p className="text-muted-foreground text-xs">
                    {t('climate.model_error', { mae: h.test_mae, base: h.persistence_mae })}
                  </p>
                </li>
              ))}
            </ul>
            <p className="text-muted-foreground text-xs">{t('climate.model_note', { period: model.test_period })}</p>
          </>
        ) : (
          <p className="text-muted-foreground">{model.reason ?? t('climate.unavailable')}</p>
        )}
      </div>
    </Section>
  );
}

function Rain({ s }: { s: ClimateSummary }) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const w = s.weather;
  if (!w.available) return null;
  const data = [
    ...w.rain_history.map((d) => ({ date: d.date, rain: d.rain_mm, forecast: false })),
    ...w.daily.map((d) => ({ date: d.date, rain: d.rain_mm, forecast: true })),
  ];
  return (
    <Section title={t('climate.rain')} icon={CloudRain} source={w.source}>
      <div className="grid grid-cols-2 gap-2">
        <Stat label={t('climate.rain_30d')} value={fmtNum(w.rain_last_30d_mm, ' mm', 1)} />
        <Stat label={t('climate.rain_7d')} value={fmtNum(w.rain_next_7d_mm, ' mm', 1)} />
      </div>
      <div className="h-44" role="img" aria-label={t('climate.rain')}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }} barCategoryGap={2}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="date" tickFormatter={(v: string) => v.slice(5)} tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} interval={6} />
            <YAxis tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} width={44} />
            <Tooltip
              formatter={(v, _n, p) => [`${v ?? '—'} mm`, (p?.payload as { forecast: boolean }).forecast ? t('climate.forecast') : t('climate.observed')]}
              labelFormatter={(l) => fmt.date(String(l))}
              contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12, color: 'var(--text)' }}
            />
            <Bar dataKey="rain" radius={[4, 4, 0, 0]}>
              {data.map((d) => (
                <Cell key={d.date} fill="var(--accent)" fillOpacity={d.forecast ? 0.45 : 1} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-muted-foreground flex flex-wrap gap-4 text-xs">
        <span className="inline-flex items-center gap-1"><span className="bg-signal size-3 rounded-sm" aria-hidden />{t('climate.observed')}</span>
        <span className="inline-flex items-center gap-1"><span className="bg-signal/45 size-3 rounded-sm" aria-hidden />{t('climate.forecast')}</span>
        <span>{t('climate.rain_unit')}</span>
      </p>
    </Section>
  );
}

function FloodCard({ d }: { d: FloodDistrict }) {
  const { t, i18n } = useTranslation('citizen');
  const [open, setOpen] = useState(false);
  const name = pickRecord(d.name, i18n.language);
  if (!d.available || !d.horizons)
    return (
      <li className="bg-surface-2 rounded-[var(--radius-lg)] p-3">
        <p className="font-medium">{name}</p>
        <Unavailable text={d.error} />
      </li>
    );
  const h72 = d.horizons['72h'];
  return (
    <li className="bg-surface-2 space-y-2 rounded-[var(--radius-lg)] p-3" data-testid="flood-district">
      <div className="flex items-center justify-between gap-2">
        <p className="font-medium">{name}</p>
        <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-semibold', RISK_TONE[h72.risk])}>{t(`climate.risk.${h72.risk}`)}</span>
      </div>
      <ul className="space-y-1">
        {(['24h', '48h', '72h'] as const).map((h) => {
          const p = d.horizons![h].probability;
          return (
            <li key={h} className="grid grid-cols-[3rem_1fr_3.5rem] items-center gap-2 text-sm">
              <span className="text-muted-foreground">{h}</span>
              <span className="bg-surface h-2 overflow-hidden rounded-full" aria-hidden>
                <span className={cn('block h-full rounded-full', p >= 0.6 ? 'bg-danger' : p >= 0.3 ? 'bg-warning' : 'bg-success')} style={{ width: `${Math.max(2, p * 100)}%` }} />
              </span>
              <span className="tabular text-end">{(p * 100).toFixed(1)}%</span>
            </li>
          );
        })}
      </ul>
      <button type="button" className="text-primary text-sm underline-offset-2 hover:underline" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {open ? t('climate.hide_why') : t('climate.why')}
      </button>
      {open && (
        <div className="space-y-1 text-sm">
          <ul className="space-y-1">
            {h72.factors.map((f) => (
              <li key={f.feature} className="flex justify-between gap-2">
                <span>{pickRecord(f.label, i18n.language)}</span>
                <span className={f.direction === 'raises' ? 'text-danger' : 'text-success'}>
                  {f.direction === 'raises' ? t('climate.raises_risk') : t('climate.lowers_risk')}
                </span>
              </li>
            ))}
          </ul>
          {d.inputs && (
            <p className="text-muted-foreground text-xs">
              {t('climate.flood_inputs', {
                rain7: d.inputs.precip_roll_7d?.toFixed(1),
                flow: d.inputs.river_discharge?.toFixed(2),
                threshold: d.threshold_m3s.toFixed(2),
              })}
            </p>
          )}
        </div>
      )}
    </li>
  );
}

function Floods() {
  const { t } = useTranslation('citizen');
  const q = useQuery({ queryKey: qk.climate.floods, queryFn: ({ signal }) => api.floods(signal), staleTime: 600_000 });
  return (
    <Section id="floods" title={t('climate.floods')} icon={Waves} source="https://open-meteo.com/en/docs/flood-api">
      <p className="text-muted-foreground text-sm">{t('climate.floods_intro')}</p>
      {q.isPending ? (
        <Skeleton className="h-40" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <ul className="grid gap-2 sm:grid-cols-2">{q.data.districts.map((d) => <FloodCard key={d.id} d={d} />)}</ul>
          <details className="text-muted-foreground text-xs">
            <summary className="cursor-pointer">{t('climate.about_model')}</summary>
            <p className="mt-1">{q.data.model.event_definition} {t('climate.trained_tested', { trained: q.data.model.trained, tested: q.data.model.tested })}</p>
            <ul className="mt-1 list-disc ps-4">{q.data.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          </details>
        </>
      )}
    </Section>
  );
}

function Drought() {
  const { t, i18n } = useTranslation('citizen');
  const q = useQuery({ queryKey: qk.climate.drought, queryFn: ({ signal }) => api.drought(signal), staleTime: 3_600_000 });
  const tone = { Normal: 'bg-success/12 text-success', Moderate: 'bg-warning/15 text-warning', Severe: 'bg-danger/12 text-danger' };
  return (
    <Section title={t('climate.drought')} icon={Droplets} source="https://open-meteo.com/en/docs/historical-weather-api">
      {q.isPending ? (
        <Skeleton className="h-32" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-muted-foreground text-xs">
                <tr className="text-start">
                  <th className="py-1 text-start font-medium">{t('climate.district')}</th>
                  <th className="py-1 text-end font-medium">{t('climate.rain_90')}</th>
                  <th className="py-1 text-end font-medium">SPI-3</th>
                  <th className="py-1 text-end font-medium">{t('climate.soil')}</th>
                  <th className="py-1 text-end font-medium">{t('climate.status')}</th>
                </tr>
              </thead>
              <tbody>
                {q.data.districts.map((d) => (
                  <tr key={d.id} className="border-t">
                    <td className="py-2">{pickRecord(d.name, i18n.language)}</td>
                    {d.available ? (
                      <>
                        <td className="tabular py-2 text-end">{`${d.rain_90d_mm} mm`}</td>
                        <td className="tabular py-2 text-end">{d.spi_3 ?? '—'}</td>
                        <td className="tabular py-2 text-end">{d.soil_moisture_z ?? '—'}</td>
                        <td className="py-2 text-end">
                          <span className={cn('rounded-full px-2 py-0.5 text-xs font-semibold', tone[d.class!])}>{pickRecord(d.class_label, i18n.language)}</span>
                        </td>
                      </>
                    ) : (
                      <td colSpan={4} className="text-muted-foreground py-2 text-end text-xs">{d.error}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-muted-foreground text-xs">{q.data.method} {q.data.limitations.join(' ')}</p>
        </>
      )}
    </Section>
  );
}

function Official({ lat, lng }: { lat?: number; lng?: number }) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const q = useQuery({ queryKey: qk.climate.official({ lat, lng }), queryFn: ({ signal }) => api.officialAlerts({ lat, lng }, signal), staleTime: 600_000 });
  const [all, setAll] = useState(false);
  return (
    <Section id="official" title={t('climate.official')} icon={ShieldAlert} source="https://sachet.ndma.gov.in/">
      {q.isPending ? (
        <Skeleton className="h-24" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data.available ? (
        <Unavailable text={q.data.error} />
      ) : (
        (() => {
          const relevant = q.data.alerts.filter((a) => a.relevant && a.active);
          const shown = all ? q.data.alerts : relevant;
          return (
            <>
              {relevant.length === 0 && <p className="text-sm">{t('climate.no_relevant_official')}</p>}
              <ul className="space-y-2">
                {shown.map((a) => (
                  <li key={`${a.id}-${a.event}`} className="bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm">
                    <p className="font-medium">{a.headline || a.event}</p>
                    <p className="text-muted-foreground text-xs">
                      {a.sender_name || a.agency} · {a.issued_at ? fmt.dateTime(a.issued_at) : ''} · {a.areas.join('; ')}
                    </p>
                    {!a.active && <p className="text-muted-foreground text-xs">{t('climate.not_active', { v: a.validity })}</p>}
                  </li>
                ))}
              </ul>
              <Button variant="ghost" size="sm" onClick={() => setAll((x) => !x)}>
                {all ? t('climate.show_relevant') : t('climate.show_all', { count: q.data.alerts.length })}
              </Button>
              <p className="text-muted-foreground text-xs">{q.data.notice}</p>
            </>
          );
        })()
      )}
    </Section>
  );
}

export default function Climate() {
  const { t, i18n } = useTranslation('citizen');
  const [here, setHere] = useState<{ lat: number; lng: number } | null>(null);
  const params = here ?? {};
  const q = useQuery({ queryKey: qk.climate.summary(params), queryFn: ({ signal }) => api.climate(params, signal), staleTime: 300_000 });
  const locate = () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => setHere({ lat: +p.coords.latitude.toFixed(3), lng: +p.coords.longitude.toFixed(3) }),
      () => toast.error(t('feed.no_gps')),
      { timeout: 10_000 },
    );
  const s = q.data;
  return (
    <PageTransition className="mx-auto max-w-5xl space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="font-display text-2xl font-semibold">{t('climate.title')}</h1>
          <p className="text-muted-foreground text-sm">
            {s ? (s.location.label ?? `${s.location.lat.toFixed(3)}, ${s.location.lng.toFixed(3)}`) : t('climate.loading')}
          </p>
        </div>
        <Button variant="outline" className="rounded-full" onClick={locate}>
          <LocateFixed className="size-4" aria-hidden />
          {t('climate.use_my_location')}
        </Button>
      </div>
      {q.isPending ? (
        <div className="grid gap-4 xl:grid-cols-2">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          {s!.warnings.length > 0 ? (
            <section className="border-warning/50 bg-warning/10 space-y-2 rounded-[var(--radius-xl)] border p-4" data-testid="warnings">
              <h2 className="inline-flex items-center gap-2 font-semibold">
                <AlertTriangle className="text-warning size-5" aria-hidden />
                {t('climate.warnings')}
              </h2>
              <ul className="space-y-2">
                {s!.warnings.map((w, i) => (
                  <li key={`${w.kind}-${i}`}>
                    <p className="font-medium">{pickRecord(w.title, i18n.language)}</p>
                    <p className="text-sm">{pickRecord(w.detail, i18n.language)}</p>
                  </li>
                ))}
              </ul>
              <p className="text-muted-foreground text-xs">{t('climate.warning_basis')}</p>
            </section>
          ) : (
            <p className="bg-success/10 text-success rounded-[var(--radius-xl)] px-4 py-3 text-sm font-medium">{t('climate.no_warnings')}</p>
          )}
          <div className="grid gap-4 xl:grid-cols-2">
            <Weather s={s!} />
            <Air s={s!} />
          </div>
          <Rain s={s!} />
        </>
      )}
      <Floods />
      <Drought />
      <Official lat={here?.lat} lng={here?.lng} />
    </PageTransition>
  );
}
