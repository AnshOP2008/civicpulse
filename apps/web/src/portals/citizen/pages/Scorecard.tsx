// City & ward scorecard (/app/scorecard): who is getting work done. A 0-100 score for the city (with its mayor, deputy
// mayor and commissioner) and for every ward (with its councillor), from this app's own complaints over the last
// 30 days, 90 days or 12 months. Your ward, the best and worst wards, a searchable ranked list, and a ward page with
// month-by-month numbers. Every name is made up (data/civic_officials.json) and the page says so.
// A "Departments" view keeps the per-department table.
import { useMemo, useState } from 'react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Building2, Info, Loader2, Map as MapIcon, MapPin, Search, ThumbsUp, TriangleAlert } from 'lucide-react';
import { Button } from '@/design/ui/button';
import { Input } from '@/design/ui/input';
import { Label } from '@/design/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/design/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/design/ui/table';
import { ErrorState, ListSkeleton, PageTransition } from '@/design/components';
import { api, qk } from '@/lib/api/endpoints';
import {
  civicApi,
  civicKeys,
  type CityScore,
  type ScoreDays,
  type ScoreMetrics,
  type ScoreRow,
  type ScorecardQuery,
} from '@/lib/api/civic';
import { useAuth } from '@/lib/auth/useAuth';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { InfoButton } from '../climate/Section';
import { GradeBadge, Person, ScoreRing, TrendTag } from '../scorecard/parts';
import { OpenData } from '../scorecard/OpenData';
import { WardSheet } from '../scorecard/WardSheet';

const ALL = 'all';
const DAYS: readonly ScoreDays[] = [30, 90, 365];
type View = 'ward' | 'department';
type Sort = 'score' | 'open' | 'slow';

function Seg<T extends string>({
  label,
  value,
  options,
  onChange,
  render,
  testid,
}: {
  label: string;
  value: T;
  options: readonly T[];
  onChange: (v: T) => void;
  render: (v: T) => string;
  testid: string;
}) {
  return (
    <div className="space-y-1">
      <span className="text-sm font-medium" id={`${testid}-label`}>
        {label}
      </span>
      <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-labelledby={`${testid}-label`}>
        {options.map((o) => (
          <button
            key={o}
            type="button"
            role="radio"
            aria-checked={value === o}
            onClick={() => onChange(o)}
            className={cn(
              'min-h-9 rounded-full border px-3 text-sm font-medium transition-colors',
              value === o ? 'bg-primary text-primary-foreground border-transparent' : 'hover:bg-surface-2',
            )}
            data-testid={`${testid}-${o}`}
          >
            {render(o)}
          </button>
        ))}
      </div>
    </div>
  );
}

function useCells() {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const dash = t('scorecard.na');
  return {
    median: (m: ScoreMetrics) => (m.median_hours == null ? dash : fmt.duration(m.median_hours * 60)),
    pct: (v: number | null) => (v == null ? dash : fmt.percent(v)),
    n: (v: number) => fmt.number(v),
  };
}

function ScoreInfo() {
  const { t } = useTranslation('citizen');
  return (
    <InfoButton label={t('scorecard.score_info_title')}>
      <p className="font-medium">{t('scorecard.score_info_title')}</p>
      <p>{t('scorecard.score_info_body')}</p>
      <p className="text-muted-foreground">{t('scorecard.fair_note')}</p>
    </InfoButton>
  );
}

/** The city: score ring, the numbers, and the three people responsible for the whole city. */
function CityCard({ city }: { city: CityScore }) {
  const { t } = useTranslation('citizen');
  const c = useCells();
  const stats: [string, string][] = [
    [t('scorecard.col_complaints'), c.n(city.total)],
    [t('scorecard.col_fixed'), c.n(city.resolved)],
    [t('scorecard.col_still_open'), c.n(city.open)],
    [t('scorecard.col_median'), c.median(city)],
    [t('scorecard.col_sla'), c.pct(city.within_sla_pct)],
  ];
  return (
    <section
      className="bg-surface space-y-4 rounded-[var(--radius-xl)] border p-4 sm:p-5"
      aria-labelledby="city-title"
      data-testid="city-card"
    >
      <div className="flex flex-wrap items-center gap-4">
        <ScoreRing s={city} />
        <div className="min-w-0 flex-1 space-y-1.5">
          <p className="text-muted-foreground inline-flex items-center gap-1.5 text-xs font-medium tracking-wide uppercase">
            <Building2 className="size-3.5" aria-hidden />
            {t('scorecard.city_label')}
          </p>
          <h2 id="city-title" className="font-display text-2xl font-semibold">
            {city.name}
            <span className="text-muted-foreground ms-2 text-sm font-normal">{city.body}</span>
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <GradeBadge s={city} size="lg" />
            <TrendTag s={city} />
            <ScoreInfo />
          </div>
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-2 md:grid-cols-5">
        {stats.map(([k, v]) => (
          <div key={k} className="bg-surface-2 rounded-[var(--radius-lg)] px-3 py-2">
            <dt className="text-muted-foreground truncate text-xs">{k}</dt>
            <dd className="font-semibold tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="space-y-2">
        <p className="text-muted-foreground text-xs">{t('scorecard.city_responsible')}</p>
        <div className="grid gap-3 md:grid-cols-3" data-testid="city-officials">
          {city.officials.map((o) => (
            <Person key={o.role} name={o.name} role={t(`scorecard.role_${o.role}`)} />
          ))}
        </div>
      </div>
    </section>
  );
}

/** One ward in the ranked list (or, compact, in the best / needs-attention boxes). */
function WardRow({
  r,
  rank,
  onOpen,
  compact,
}: {
  r: ScoreRow;
  rank: number | null;
  onOpen: () => void;
  compact?: boolean;
}) {
  const { t } = useTranslation('citizen');
  const c = useCells();
  const fixedPct = r.total ? (100 * r.resolved) / r.total : 0;
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        'hover:bg-surface-2 focus-visible:outline-primary w-full rounded-[var(--radius-lg)] text-start transition-colors focus-visible:outline-2',
        compact ? 'px-2 py-2' : 'bg-surface border px-3 py-3',
      )}
      data-testid="ward-row"
      data-ward={r.id}
    >
      <div className="flex items-center gap-3">
        <span
          className={cn(
            'bg-surface-2 grid shrink-0 place-items-center rounded-full font-semibold tabular-nums',
            compact ? 'size-7 text-xs' : 'size-8 text-sm',
          )}
          aria-label={rank ? t('scorecard.rank', { rank, of: '' }) : undefined}
        >
          {rank ?? '–'}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">
            {r.name.en}
            {!compact && r.zone && r.zone !== r.name.en && <span className="text-muted-foreground ms-1.5 text-xs font-normal">{r.zone}</span>}
          </p>
          {r.councillor && (
            <p className="text-muted-foreground truncate text-xs">
              {t('scorecard.role_councillor')}: {r.councillor}
            </p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <GradeBadge s={r} short={compact} />
          <TrendTag s={r} />
        </div>
      </div>
      {!compact && (
        <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs md:grid-cols-4">
          <div className="col-span-2 space-y-1 md:col-span-1">
            <p className="text-muted-foreground">{t('scorecard.fixed_of', { fixed: r.resolved, total: r.total })}</p>
            <div className="bg-surface-2 h-1.5 overflow-hidden rounded-full" aria-hidden>
              <div className="bg-primary h-full rounded-full" style={{ width: `${fixedPct}%` }} />
            </div>
          </div>
          <p>
            <span className="text-muted-foreground block">{t('scorecard.col_still_open')}</span>
            <span className="font-semibold tabular-nums">{c.n(r.open)}</span>
          </p>
          <p>
            <span className="text-muted-foreground block">{t('scorecard.col_median')}</span>
            <span className="font-semibold tabular-nums">{c.median(r)}</span>
          </p>
          <p>
            <span className="text-muted-foreground block">{t('scorecard.col_sla')}</span>
            <span className="font-semibold tabular-nums">{c.pct(r.within_sla_pct)}</span>
          </p>
        </div>
      )}
    </button>
  );
}

function nearestWard(wards: { id: string; centroid: { lat: number; lng: number } }[], home: { lat: number; lng: number }) {
  let best: string | null = null;
  let bd = Infinity;
  for (const w of wards) {
    const d = (w.centroid.lat - home.lat) ** 2 + (w.centroid.lng - home.lng) ** 2;
    if (d < bd) {
      bd = d;
      best = w.id;
    }
  }
  return best;
}

function WardsView({ rows, days }: { rows: ScoreRow[]; days: ScoreDays }) {
  const { t } = useTranslation('citizen');
  const { profile } = useAuth();
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState<Sort>('score');
  const [open, setOpen] = useState<ScoreRow | null>(null);
  const wards = useQuery({ queryKey: qk.meta.wards, queryFn: ({ signal }) => api.wards(signal), staleTime: Infinity });

  // Rank by score (ties: more complaints fixed first); wards without a score come last, unranked.
  const ranked = useMemo(
    () =>
      [...rows].sort(
        (a, b) =>
          (b.score ?? -1) - (a.score ?? -1) ||
          b.resolved / Math.max(1, b.total) - a.resolved / Math.max(1, a.total) ||
          a.name.en.localeCompare(b.name.en),
      ),
    [rows],
  );
  const rankOf = useMemo(() => {
    const m = new Map<string, number>();
    ranked.forEach((r, i) => r.score != null && m.set(r.id, i + 1));
    return m;
  }, [ranked]);
  const scoredCount = rankOf.size;

  const home = profile?.home;
  const homeId = home && wards.data ? nearestWard(wards.data, home) : null;
  const mine = homeId ? rows.find((r) => r.id === homeId) : undefined;

  const scored = ranked.filter((r) => r.score != null);
  const best = scored.slice(0, 3);
  const worst = scored.slice(-3).reverse();

  const needle = search.trim().toLowerCase();
  const list = ranked
    .filter((r) => !needle || r.name.en.toLowerCase().includes(needle) || (r.councillor ?? '').toLowerCase().includes(needle))
    .sort((a, b) =>
      sort === 'open'
        ? b.open - a.open
        : sort === 'slow'
          ? (b.median_hours ?? -1) - (a.median_hours ?? -1)
          : (rankOf.get(a.id) ?? 999) - (rankOf.get(b.id) ?? 999),
    );

  return (
    <>
      {mine ? (
        <section className="border-primary/40 bg-primary/5 space-y-2 rounded-[var(--radius-xl)] border p-3" data-testid="your-ward">
          <p className="text-primary inline-flex items-center gap-1.5 px-1 text-xs font-semibold tracking-wide uppercase">
            <MapPin className="size-3.5" aria-hidden />
            {t('scorecard.your_ward')}
            {rankOf.get(mine.id) && (
              <span className="text-muted-foreground font-medium normal-case">
                · {t('scorecard.rank', { rank: rankOf.get(mine.id), of: scoredCount })}
              </span>
            )}
          </p>
          <WardRow r={mine} rank={rankOf.get(mine.id) ?? null} onOpen={() => setOpen(mine)} />
        </section>
      ) : (
        profile?.role === 'citizen' &&
        !home && (
          <p className="text-muted-foreground text-sm">
            <Link to="/app/profile" className="text-primary underline-offset-2 hover:underline">
              {t('scorecard.set_home')}
            </Link>
          </p>
        )
      )}

      {scored.length >= 6 && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(
            [
              ['best', best, ThumbsUp, 'text-success'],
              ['worst', worst, TriangleAlert, 'text-danger'],
            ] as const
          ).map(([k, items, Icon, tone]) => (
            <section key={k} className="bg-surface min-w-0 rounded-[var(--radius-xl)] border p-3" data-testid={`highlight-${k}`}>
              <h2 className="mb-1 flex items-center gap-2 px-2 font-semibold">
                <Icon className={cn('size-4', tone)} aria-hidden />
                {t(`scorecard.${k}`)}
              </h2>
              <div className="divide-y">
                {items.map((r) => (
                  <WardRow key={r.id} r={r} rank={rankOf.get(r.id) ?? null} onOpen={() => setOpen(r)} compact />
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      <section className="space-y-3" aria-labelledby="all-wards">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="all-wards" className="font-display text-lg font-semibold">
            {t('scorecard.all_wards_heading', { count: rows.length })}
          </h2>
          <div className="flex w-full flex-wrap items-end gap-3 sm:w-auto">
            <div className="relative min-w-0 flex-1 sm:w-64 sm:flex-none">
              <Search className="text-muted-foreground pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2" aria-hidden />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t('scorecard.search')}
                aria-label={t('scorecard.search')}
                className="ps-9"
                data-testid="ward-search"
              />
            </div>
            <Seg
              label={t('scorecard.sort')}
              value={sort}
              options={['score', 'open', 'slow'] as const}
              onChange={setSort}
              render={(v) => t(`scorecard.sort_${v}`)}
              testid="ward-sort"
            />
          </div>
        </div>
        {list.length === 0 ? (
          <p className="text-muted-foreground py-6 text-center text-sm">{t('scorecard.no_match')}</p>
        ) : (
          <ul className="grid grid-cols-1 gap-2 lg:grid-cols-2" data-testid="ward-list">
            {list.map((r) => (
              <li key={r.id} className="min-w-0">
                <WardRow r={r} rank={rankOf.get(r.id) ?? null} onOpen={() => setOpen(r)} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <WardSheet
        row={open}
        days={days}
        rank={open ? (rankOf.get(open.id) ?? null) : null}
        of={scoredCount}
        onOpenChange={(o) => !o && setOpen(null)}
      />
    </>
  );
}

/** The per-department table (open, fixed, time to fix, on time, reopened, appealed, score). */
function DepartmentsView({ days }: { days: ScoreDays }) {
  const { t } = useTranslation('citizen');
  const { t: tc } = useTranslation('common');
  const c = useCells();
  const [filter, setFilter] = useState<string>(ALL);
  const wards = useQuery({ queryKey: qk.meta.wards, queryFn: ({ signal }) => api.wards(signal), staleTime: Infinity });
  const params: ScorecardQuery = { days, by: 'department', ...(filter !== ALL ? { ward: filter } : {}) };
  const q = useQuery({
    queryKey: civicKeys.scorecard(params),
    queryFn: ({ signal }) => civicApi.scorecard(params, signal),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
  const nameOf = (r: ScoreRow) => tc(`departments.${r.id}`, { defaultValue: r.name.en });
  const rows = [...(q.data?.rows ?? [])].sort((a, b) => b.total - a.total || nameOf(a).localeCompare(nameOf(b)));
  return (
    <section className="space-y-3">
      <div className="min-w-0 space-y-1 sm:w-60">
        <Label htmlFor="score-filter">{t('scorecard.only_ward')}</Label>
        <Select value={filter} onValueChange={setFilter}>
          <SelectTrigger id="score-filter" className="w-full" data-testid="score-filter">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{t('scorecard.all_wards')}</SelectItem>
            {(wards.data ?? []).map((w) => (
              <SelectItem key={w.id} value={w.id}>
                {w.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {q.isPending ? (
        <ListSkeleton rows={4} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <ul className="grid gap-2 sm:hidden" data-testid="score-cards">
            {rows.map((r) => (
              <li key={r.id} className="bg-surface space-y-2 rounded-[var(--radius-lg)] border p-3" data-testid="score-card">
                <div className="flex items-center justify-between gap-2">
                  <p className="min-w-0 truncate font-semibold">{nameOf(r)}</p>
                  <GradeBadge s={r} />
                </div>
                <dl className="grid grid-cols-3 gap-2 text-sm">
                  {(
                    [
                      [t('scorecard.col_filed'), c.n(r.total)],
                      [t('scorecard.col_still_open'), c.n(r.open)],
                      [t('scorecard.col_median'), c.median(r)],
                    ] as const
                  ).map(([k, v]) => (
                    <div key={k} className="min-w-0">
                      <dt className="text-muted-foreground truncate text-xs">{k}</dt>
                      <dd className="font-semibold tabular-nums">{v}</dd>
                    </div>
                  ))}
                </dl>
              </li>
            ))}
          </ul>
          <div className="bg-surface hidden overflow-x-auto rounded-[var(--radius-lg)] border sm:block">
            <Table data-testid="score-table">
              <TableHeader>
                <TableRow>
                  <TableHead>{t('scorecard.by_department')}</TableHead>
                  <TableHead>{t('scorecard.col_score')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_filed')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_still_open')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_fixed')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_median')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_sla')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_reopen')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_appeal')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.id} className={cn(r.low_sample && 'text-muted-foreground')}>
                    <TableCell className="font-medium">{nameOf(r)}</TableCell>
                    <TableCell>
                      <GradeBadge s={r} />
                    </TableCell>
                    <TableCell className="text-end tabular-nums">{c.n(r.total)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.n(r.open)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.n(r.resolved)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.median(r)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.pct(r.within_sla_pct)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.pct(r.reopen_rate_pct)}</TableCell>
                    <TableCell className="text-end tabular-nums">{c.pct(r.appeal_rate_pct)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-muted-foreground text-xs">{t('scorecard.legend')}</p>
        </>
      )}
    </section>
  );
}

export default function Scorecard() {
  const { t } = useTranslation('citizen');
  const [days, setDays] = useState<ScoreDays>(365);
  const [view, setView] = useState<View>('ward');

  const params: ScorecardQuery = { days, by: 'ward' };
  const q = useQuery({
    queryKey: civicKeys.scorecard(params),
    queryFn: ({ signal }) => civicApi.scorecard(params, signal),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  return (
    <PageTransition className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold">{t('scorecard.title')}</h1>
          <p className="text-muted-foreground max-w-2xl text-sm">{t('scorecard.subtitle')}</p>
        </div>
        <Button asChild variant="outline" className="touch-target">
          <Link to="/app/map">
            <MapIcon className="size-4" aria-hidden />
            {t('scorecard.map_link')}
          </Link>
        </Button>
      </header>

      <aside className="bg-surface-2 flex items-start gap-2 rounded-[var(--radius-lg)] border px-3 py-2 text-sm" data-testid="scorecard-note">
        <Info className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
        <p className="min-w-0 flex-1">
          <span className="font-medium">{t('scorecard.demo_names')}</span>{' '}
          <span className="text-muted-foreground">{t('scorecard.note_body', { period: days === 365 ? t('scorecard.period_365') : t('scorecard.period_days', { days }) })}</span>
        </p>
      </aside>

      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end sm:gap-6">
        <Seg
          label={t('scorecard.window')}
          value={String(days) as '30' | '90' | '365'}
          options={DAYS.map(String) as ('30' | '90' | '365')[]}
          onChange={(v) => setDays(Number(v) as ScoreDays)}
          render={(v) => (v === '365' ? t('scorecard.last_year') : t('scorecard.last_days', { days: Number(v) }))}
          testid="score-days"
        />
        <Seg
          label={t('scorecard.view')}
          value={view}
          options={['ward', 'department'] as const}
          onChange={setView}
          render={(v) => t(`scorecard.view_${v}`)}
          testid="score-by"
        />
        {q.isFetching && <Loader2 className="text-muted-foreground mb-2 size-4 animate-spin" aria-label={t('scorecard.loading')} />}
      </div>

      {view === 'department' ? (
        <DepartmentsView days={days} />
      ) : q.isPending ? (
        <ListSkeleton rows={5} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <CityCard city={q.data.city} />
          <WardsView rows={q.data.rows} days={days} />
        </>
      )}
      <OpenData />
    </PageTransition>
  );
}
