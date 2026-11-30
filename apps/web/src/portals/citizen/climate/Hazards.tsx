// Climate hazards linked to civic complaints: the heatwave card, "complaints since the rain", and the Hyderabad
// waterlogging risk index (map + legend + how it is built + how well it checks out).
import { lazy, Suspense } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { CloudRainWind, Droplets, Sun } from 'lucide-react';
import type { HeatOutlook, RainImpactCategory, Status } from '@contracts/types';
import { ErrorState, Skeleton, StatusChip } from '@/design/components';
import { api, qk } from '@/lib/api/endpoints';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { Section, Stat, Unavailable } from './Section';

const HotspotMap = lazy(() => import('./HotspotMap'));
const LEVEL_TONE = { high: 'bg-danger/12 text-danger', medium: 'bg-warning/15 text-warning', low: 'bg-success/12 text-success' };
const LEVEL_DOT = { high: 'bg-danger', medium: 'bg-warning', low: 'bg-success' };
const RI_CATS: RainImpactCategory[] = ['drainage', 'water', 'roads', 'power'];

// ---------------------------------------------------------------- heat
export function HeatCard({ heat }: { heat: HeatOutlook }) {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const lang = i18n.language === 'hi' ? 'hi' : 'en';
  const days = heat.days.slice(0, 5);
  return (
    <Section
      id="heat"
      title={t('climate.heat_title')}
      icon={Sun}
      source="https://open-meteo.com/en/docs/historical-weather-api"
      className={heat.level ? (heat.level === 'severe' ? 'border-danger/60' : 'border-warning/60') : undefined}
    >
      {heat.level ? (
        <p className={cn('inline-flex rounded-full px-3 py-1 text-sm font-semibold', heat.level === 'severe' ? 'bg-danger/12 text-danger' : 'bg-warning/15 text-warning')} data-testid="heat-level">
          {t(`climate.heat_level_${heat.level}`)}
        </p>
      ) : (
        <p className="text-sm" data-testid="heat-level">{t('climate.heat_none')}</p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-muted-foreground text-xs">
            <tr>
              <th className="py-1 text-start font-medium">{t('climate.heat_day')}</th>
              <th className="py-1 text-end font-medium">{t('climate.heat_max')}</th>
              <th className="py-1 text-end font-medium">{t('climate.heat_normal')}</th>
              <th className="py-1 text-end font-medium">{t('climate.heat_departure')}</th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date} className="border-t">
                <td className="py-1.5">{fmt.weekday(d.date)}</td>
                <td className="tabular py-1.5 text-end">{d.t_max == null ? '—' : `${d.t_max.toFixed(1)}°`}</td>
                <td className="tabular py-1.5 text-end">{d.normal == null ? '—' : `${d.normal.toFixed(1)}°`}</td>
                <td className={cn('tabular py-1.5 text-end', d.level === 'severe' ? 'text-danger font-semibold' : d.level ? 'text-warning font-semibold' : '')}>
                  {d.departure == null ? '—' : `${d.departure > 0 ? '+' : ''}${d.departure.toFixed(1)}°`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details open={!!heat.level} className="bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm">
        <summary className="cursor-pointer font-medium">{t('climate.heat_safety')}</summary>
        <ul className="mt-2 list-disc space-y-1 ps-5">
          {heat.safety[lang].map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </details>
      <p className="text-muted-foreground text-xs">
        {t('climate.heat_criteria')} {heat.normals_apply ? t('climate.heat_normals_note') : t('climate.heat_far')}
      </p>
    </Section>
  );
}

// ---------------------------------------------------------------- complaints since the rain
export function RainImpactSection({ lat, lng }: { lat?: number; lng?: number }) {
  const { t, i18n } = useTranslation('citizen');
  const fmt = useLangFormat();
  const params = lat != null && lng != null ? { lat, lng } : {};
  const q = useQuery({ queryKey: qk.climate.rainImpact(params), queryFn: ({ signal }) => api.rainImpact(params, signal), staleTime: 600_000 });
  return (
    <Section id="rain-impact" title={t('climate.ri_title')} icon={CloudRainWind} source="https://open-meteo.com/en/docs">
      {q.isPending ? (
        <Skeleton className="h-24" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data.available ? (
        <Unavailable text={q.data.error} />
      ) : !q.data.rained ? (
        <p className="text-sm" data-testid="rain-impact-none">
          {t('climate.ri_no_rain', { mm: (q.data.rain_48h_mm ?? 0).toFixed(1), t: q.data.threshold_mm })}
        </p>
      ) : (
        <>
          <p className="text-sm">
            {t('climate.ri_summary', {
              mm: (q.data.rain_48h_mm ?? 0).toFixed(1),
              since: q.data.rain_started ? fmt.dateTime(q.data.rain_started) : '—',
              km: q.data.radius_km,
            })}
          </p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="rain-impact-counts">
            {RI_CATS.map((c) => (
              <Stat key={c} label={t(`feed.categories.${c}`, { defaultValue: c })} value={q.data.counts?.[c] ?? 0} />
            ))}
          </div>
          <p className="text-muted-foreground text-xs">{t('climate.ri_total', { n: q.data.total ?? 0 })}</p>
          {(q.data.complaints ?? []).length === 0 ? (
            <p className="text-sm">{t('climate.ri_empty')}</p>
          ) : (
            <ul className="max-h-72 space-y-2 overflow-y-auto">
              {q.data.complaints!.map((c) => (
                <li key={c.id} className="bg-surface-2 flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-lg)] p-2.5 text-sm">
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{c.title[i18n.language] ?? c.title.en ?? c.title.original ?? c.id}</p>
                    <p className="text-muted-foreground text-xs">
                      {t(`feed.categories.${c.category}`, { defaultValue: c.category })} · {c.place ?? '—'} · {`${c.distance_km} km`} · {fmt.relative(c.created_at)}
                    </p>
                  </div>
                  <StatusChip status={c.status as Status} size="sm" />
                </li>
              ))}
            </ul>
          )}
          <p className="text-muted-foreground text-xs">{t('climate.ri_basis')}</p>
        </>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------- waterlogging risk index
export function WaterloggingHotspots() {
  const { t } = useTranslation('citizen');
  const q = useQuery({ queryKey: qk.climate.waterlogging, queryFn: ({ signal }) => api.waterlogging(signal), staleTime: 3_600_000 });
  return (
    <Section id="waterlogging" title={t('climate.hz_wl_title')} icon={Droplets} source={q.data?.inputs.elevation_source_url}>
      <p className="text-muted-foreground text-sm">{t('climate.hz_wl_intro')}</p>
      {q.isPending ? (
        <Skeleton className="h-80" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        (() => {
          const d = q.data;
          const v = d.validation;
          const w = d.score_weights;
          return (
            <>
              <Suspense fallback={<Skeleton className="h-[340px]" />}>
                <HotspotMap spots={d.localities} />
              </Suspense>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs" aria-label={t('climate.hz_legend')}>
                <span className="text-muted-foreground font-medium">{t('climate.hz_legend')}</span>
                {(['high', 'medium', 'low'] as const).map((l) => (
                  <span key={l} className="inline-flex items-center gap-1.5">
                    <span className={cn('size-3 rounded-full opacity-70', LEVEL_DOT[l])} aria-hidden />
                    {t(`climate.hz_level_${l}`)}
                  </span>
                ))}
              </div>
              <ol className="grid gap-2 sm:grid-cols-2" data-testid="wl-list">
                {d.localities
                  .filter((x) => x.level !== 'low')
                  .map((x) => (
                    <li key={x.id} className="bg-surface-2 flex items-start justify-between gap-2 rounded-[var(--radius-lg)] p-2.5 text-sm">
                      <div className="min-w-0">
                        <p className="font-medium">{x.name}</p>
                        <p className="text-muted-foreground text-xs">
                          {x.named_in_2019_list ? `${t('climate.hz_listed')} · ` : ''}
                          {t('climate.hz_reports', { n: x.reports_12m })}
                        </p>
                      </div>
                      <span className="flex shrink-0 flex-col items-end gap-1">
                        <span className={cn('rounded-full px-2 py-0.5 text-xs font-semibold', LEVEL_TONE[x.level])}>{t(`climate.hz_level_${x.level}`)}</span>
                        <span className="tabular text-muted-foreground text-xs">{t('climate.hz_score')} {x.score.toFixed(2)}</span>
                      </span>
                    </li>
                  ))}
              </ol>
              <p className="text-sm">
                {t('climate.hz_alert_rule', { day: d.thresholds.heavy_day_mm, hour: d.thresholds.intense_hourly_mm, km: d.thresholds.near_hotspot_km })}
              </p>
              <details className="bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm" data-testid="wl-how">
                <summary className="cursor-pointer font-medium">{t('climate.hz_how')}</summary>
                <ul className="mt-2 list-disc space-y-1 ps-5">
                  <li>{t('climate.hz_how_terrain')}</li>
                  <li>{t('climate.hz_how_rain')}</li>
                  <li>
                    {t('climate.hz_how_list')}{' '}
                    <a className="text-primary underline-offset-2 hover:underline" href={d.listed_source_url} target="_blank" rel="noreferrer">
                      {t('climate.hz_list_source')}
                    </a>
                  </li>
                  <li>{t('climate.hz_how_reports')}</li>
                  <li>{t('climate.hz_how_score', { s: w.static, l: w.listed, r: w.reports })}</li>
                </ul>
                <p className="text-warning mt-2 font-medium" data-testid="wl-validation">
                  {t('climate.hz_validation', {
                    named: v.n_named,
                    other: v.n_not_named,
                    auc: v.auc_index.toFixed(2),
                    lo: v.auc_index_95ci_bootstrap[0].toFixed(2),
                    hi: v.auc_index_95ci_bootstrap[1].toFixed(2),
                  })}
                </p>
              </details>
            </>
          );
        })()
      )}
    </Section>
  );
}

