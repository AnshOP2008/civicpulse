// Citizen map (/app/map): complaints and community feed posts on one map, filtered by department and status,
// with ward shading by number of reports. Public-safe data only (GET /public/civic-map): no reporter names,
// complaint dots moved up to ~75 m from the real spot. Tapping a dot opens the complaint or the post.
import { lazy, Suspense, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { BarChart3, Loader2, ShieldCheck } from 'lucide-react';
import type { DepartmentId } from '@contracts/types';
import { Button } from '@/design/ui/button';
import { Label } from '@/design/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/design/ui/select';
import { Skeleton } from '@/design/ui/skeleton';
import { Switch } from '@/design/ui/switch';
import { ErrorState, MapChunkBoundary, PageTransition } from '@/design/components';
import { api, qk } from '@/lib/api/endpoints';
import { civicApi, civicKeys, type CivicMapItem, type StatusGroup } from '@/lib/api/civic';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { DEPARTMENT_IDS } from './nearbyGeo';

const CivicMapView = lazy(() => import('./CivicMapView'));
const STATUSES = ['all', 'open', 'in_progress', 'resolved'] as const;
type StatusFilter = (typeof STATUSES)[number];
const MAP_H = 'min(62vh, 520px)';

export default function CivicMap() {
  const { t } = useTranslation('citizen');
  const { t: tc } = useTranslation('common');
  const fmt = useLangFormat();
  const navigate = useNavigate();
  const [category, setCategory] = useState<DepartmentId | 'all'>('all');
  const [status, setStatus] = useState<StatusFilter>('all');
  const [showComplaints, setShowComplaints] = useState(true);
  const [showPosts, setShowPosts] = useState(true);
  const [showWards, setShowWards] = useState(true);

  const params = {
    days: 90,
    ...(category !== 'all' ? { category } : {}),
    ...(status !== 'all' ? { status: status as StatusGroup } : {}),
  };
  const q = useQuery({
    queryKey: civicKeys.map(params),
    queryFn: ({ signal }) => civicApi.map(params, signal),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const geo = useQuery({
    queryKey: qk.meta.wardsGeoJSON,
    queryFn: ({ signal }) => api.wardsGeoJSON(signal),
    staleTime: Infinity,
    enabled: showWards,
  });

  const all = q.data?.items ?? [];
  const items = all.filter((i) => (i.kind === 'complaint' ? showComplaints : showPosts));
  const nComplaints = all.filter((i) => i.kind === 'complaint').length;
  const nPosts = all.length - nComplaints;
  const topWards = [...(q.data?.wards ?? [])].filter((w) => w.count > 0).sort((a, b) => b.count - a.count).slice(0, 5);

  const open = (it: CivicMapItem) => {
    if (it.kind === 'post') navigate(`/app/posts/${it.id}`);
    else
      navigate(`/app/complaints/${it.id}`, {
        state: { summary: { title: it.title, category: it.category, status: it.status } },
      });
  };

  return (
    <PageTransition className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold">{t('civicmap.title')}</h1>
          <p className="text-muted-foreground text-sm">{t('civicmap.subtitle')}</p>
        </div>
        <Button asChild variant="outline" className="touch-target">
          <Link to="/app/scorecard" data-testid="map-to-scorecard">
            <BarChart3 className="size-4" aria-hidden />
            {t('civicmap.scorecard_link')}
          </Link>
        </Button>
      </header>

      <div className="bg-surface flex flex-col gap-3 rounded-[var(--radius-lg)] border p-3 sm:flex-row sm:flex-wrap sm:items-end">
        <div className="min-w-0 space-y-1 sm:w-56">
          <Label htmlFor="map-category">{t('civicmap.category')}</Label>
          <Select value={category} onValueChange={(v) => setCategory(v as DepartmentId | 'all')}>
            <SelectTrigger id="map-category" className="w-full" data-testid="map-category">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('civicmap.all_categories')}</SelectItem>
              {DEPARTMENT_IDS.map((d) => (
                <SelectItem key={d} value={d}>
                  {tc(`departments.${d}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="min-w-0 space-y-1">
          <span className="text-sm font-medium" id="map-status-label">
            {t('civicmap.status')}
          </span>
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-labelledby="map-status-label">
            {STATUSES.map((s) => (
              <button
                key={s}
                type="button"
                role="radio"
                aria-checked={status === s}
                onClick={() => setStatus(s)}
                className={cn(
                  'min-h-9 rounded-full border px-3 text-sm font-medium transition-colors',
                  status === s ? 'bg-primary text-primary-foreground border-transparent' : 'hover:bg-surface-2',
                )}
                data-testid={`map-status-${s}`}
              >
                {t(`civicmap.status_${s}`)}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-2 sm:ms-auto">
          {(
            [
              ['complaints', showComplaints, setShowComplaints],
              ['posts', showPosts, setShowPosts],
              ['wards', showWards, setShowWards],
            ] as const
          ).map(([k, on, set]) => (
            <div key={k} className="flex items-center gap-2">
              <Switch id={`layer-${k}`} checked={on} onCheckedChange={set} data-testid={`layer-${k}`} />
              <Label htmlFor={`layer-${k}`} className="text-sm">
                {t(`civicmap.layer_${k}`)}
              </Label>
            </div>
          ))}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,1fr)] lg:items-start">
        <div className="space-y-2">
          {q.isError && !q.data ? (
            <ErrorState error={q.error} onRetry={() => q.refetch()} />
          ) : (
            <MapChunkBoundary height={MAP_H}>
              <Suspense fallback={<Skeleton className="w-full rounded-[var(--radius-lg)]" style={{ height: MAP_H }} />}>
                <CivicMapView
                  items={items}
                  wards={q.data?.wards ?? []}
                  geo={geo.data}
                  showWards={showWards}
                  height={MAP_H}
                  ariaLabel={t('civicmap.map_label')}
                  onOpen={open}
                />
              </Suspense>
            </MapChunkBoundary>
          )}
          <p className="text-muted-foreground flex items-center gap-2 text-xs" aria-live="polite">
            {q.isFetching && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
            {q.data
              ? t('civicmap.counts', { complaints: fmt.number(nComplaints), posts: fmt.number(nPosts) })
              : t('civicmap.loading')}
          </p>
        </div>

        <aside className="space-y-3">
          <section className="bg-surface space-y-2 rounded-[var(--radius-lg)] border p-3 text-sm">
            <h2 className="font-semibold">{t('civicmap.legend')}</h2>
            <p className="flex items-center gap-2">
              <span className="bg-text inline-block size-3 rounded-full" aria-hidden />
              {t('civicmap.legend_complaint')}
            </p>
            <p className="flex items-center gap-2">
              <span className="border-text inline-block size-3 rounded-full border-[3px]" aria-hidden />
              {t('civicmap.legend_post')}
            </p>
            <div className="space-y-1">
              <div
                className="h-2.5 rounded-full"
                style={{ background: 'linear-gradient(90deg, transparent, var(--danger))' }}
                aria-hidden
              />
              <p className="text-muted-foreground flex justify-between text-xs">
                <span>{t('civicmap.legend_fewer')}</span>
                <span>{t('civicmap.legend_more')}</span>
              </p>
            </div>
            <p className="text-muted-foreground text-xs">{t('civicmap.legend_color')}</p>
          </section>
          {topWards.length > 0 && (
            <section className="bg-surface space-y-2 rounded-[var(--radius-lg)] border p-3 text-sm">
              <h2 className="font-semibold">{t('civicmap.top_wards')}</h2>
              <ol className="space-y-1" data-testid="map-top-wards">
                {topWards.map((w) => (
                  <li key={w.ward_id} className="flex justify-between gap-2">
                    <span className="truncate">{w.name}</span>
                    <span className="font-mono tabular-nums">{fmt.number(w.count)}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}
          <p className="text-muted-foreground flex gap-2 text-xs">
            <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
            {t('civicmap.privacy', { m: q.data?.jitter_m ?? 75 })}
          </p>
        </aside>
      </div>
    </PageTransition>
  );
}
