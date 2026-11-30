// Public ward scorecard (/app/scorecard): per ward or per department, over the last 30 or 90 days — open and
// resolved counts, median time to resolve, % resolved within the SLA, reopen and appeal rates.
// Computed by GET /public/scorecard from this app's own complaints only; the page says so.
import { useState } from 'react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Info, Loader2, Map as MapIcon } from 'lucide-react';
import { Button } from '@/design/ui/button';
import { Label } from '@/design/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/design/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/design/ui/table';
import { ErrorState, ListSkeleton, PageTransition } from '@/design/components';
import { api, qk } from '@/lib/api/endpoints';
import { civicApi, civicKeys, type ScoreMetrics, type ScoreRow, type ScorecardQuery } from '@/lib/api/civic';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { DEPARTMENT_IDS } from './nearbyGeo';

const ALL = 'all';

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

function RowCard({ r, name }: { r: ScoreRow; name: string }) {
  const { t } = useTranslation('citizen');
  const c = useCells();
  const stats: [string, string][] = [
    [t('scorecard.col_open'), c.n(r.open)],
    [t('scorecard.col_resolved'), c.n(r.resolved)],
    [t('scorecard.col_median'), c.median(r)],
    [t('scorecard.col_sla'), c.pct(r.within_sla_pct)],
    [t('scorecard.col_reopen'), c.pct(r.reopen_rate_pct)],
    [t('scorecard.col_appeal'), c.pct(r.appeal_rate_pct)],
  ];
  return (
    <li className="bg-surface space-y-2 rounded-[var(--radius-lg)] border p-3" data-testid="score-card">
      <div className="flex items-baseline justify-between gap-2">
        <p className="min-w-0 truncate font-semibold">{name}</p>
        <span className="text-muted-foreground shrink-0 text-xs">
          {t('scorecard.filed', { count: r.total })}
        </span>
      </div>
      {r.low_sample && <p className="text-warning text-xs">{t('scorecard.low_sample')}</p>}
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {stats.map(([k, v]) => (
          <div key={k} className="min-w-0">
            <dt className="text-muted-foreground truncate text-xs">{k}</dt>
            <dd className="font-mono font-semibold tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
    </li>
  );
}

export default function Scorecard() {
  const { t, i18n } = useTranslation('citizen');
  const { t: tc } = useTranslation('common');
  const c = useCells();
  const [days, setDays] = useState<30 | 90>(30);
  const [by, setBy] = useState<'ward' | 'department'>('ward');
  const [filter, setFilter] = useState<string>(ALL);

  const params: ScorecardQuery = {
    days,
    by,
    ...(filter !== ALL ? (by === 'ward' ? { department: filter } : { ward: filter }) : {}),
  };
  const q = useQuery({
    queryKey: civicKeys.scorecard(params),
    queryFn: ({ signal }) => civicApi.scorecard(params, signal),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
  const wards = useQuery({
    queryKey: qk.meta.wards,
    queryFn: ({ signal }) => api.wards(signal),
    staleTime: Infinity,
  });

  const nameOf = (r: ScoreRow) =>
    by === 'department'
      ? tc(`departments.${r.id}`, { defaultValue: r.name.en })
      : (i18n.language.startsWith('hi') && r.name.hi) || r.name.en;
  const rows = [...(q.data?.rows ?? [])].sort((a, b) => b.total - a.total || nameOf(a).localeCompare(nameOf(b)));
  const o = q.data?.overall;

  return (
    <PageTransition className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold">{t('scorecard.title')}</h1>
          <p className="text-muted-foreground text-sm">{t('scorecard.subtitle')}</p>
        </div>
        <Button asChild variant="outline" className="touch-target">
          <Link to="/app/map">
            <MapIcon className="size-4" aria-hidden />
            {t('scorecard.map_link')}
          </Link>
        </Button>
      </header>

      <aside
        className="bg-surface-2 flex gap-2 rounded-[var(--radius-lg)] border p-3 text-sm"
        data-testid="scorecard-note"
      >
        <Info className="text-primary mt-0.5 size-4 shrink-0" aria-hidden />
        <div className="space-y-1">
          <p className="font-medium">{t('scorecard.note_title')}</p>
          <p className="text-muted-foreground">{t('scorecard.note_body', { days })}</p>
        </div>
      </aside>

      <div className="bg-surface flex flex-col gap-3 rounded-[var(--radius-lg)] border p-3 sm:flex-row sm:flex-wrap sm:items-end">
        <Seg
          label={t('scorecard.window')}
          value={String(days) as '30' | '90'}
          options={['30', '90'] as const}
          onChange={(v) => setDays(Number(v) as 30 | 90)}
          render={(v) => t('scorecard.last_days', { days: Number(v) })}
          testid="score-days"
        />
        <Seg
          label={t('scorecard.group')}
          value={by}
          options={['ward', 'department'] as const}
          onChange={(v) => {
            setBy(v);
            setFilter(ALL);
          }}
          render={(v) => t(`scorecard.by_${v}`)}
          testid="score-by"
        />
        <div className="min-w-0 space-y-1 sm:w-60">
          <Label htmlFor="score-filter">
            {by === 'ward' ? t('scorecard.only_department') : t('scorecard.only_ward')}
          </Label>
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger id="score-filter" className="w-full" data-testid="score-filter">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>
                {by === 'ward' ? t('scorecard.all_departments') : t('scorecard.all_wards')}
              </SelectItem>
              {by === 'ward'
                ? DEPARTMENT_IDS.map((d) => (
                    <SelectItem key={d} value={d}>
                      {tc(`departments.${d}`)}
                    </SelectItem>
                  ))
                : (wards.data ?? []).map((w) => (
                    <SelectItem key={w.id} value={w.id}>
                      {w.name}
                    </SelectItem>
                  ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {o && (
        <section className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6" aria-label={t('scorecard.overall')}>
          {(
            [
              [t('scorecard.col_open'), c.n(o.open)],
              [t('scorecard.col_resolved'), c.n(o.resolved)],
              [t('scorecard.col_median'), c.median(o)],
              [t('scorecard.col_sla'), c.pct(o.within_sla_pct)],
              [t('scorecard.col_reopen'), c.pct(o.reopen_rate_pct)],
              [t('scorecard.col_appeal'), c.pct(o.appeal_rate_pct)],
            ] as const
          ).map(([k, v]) => (
            <div key={k} className="bg-surface rounded-[var(--radius-lg)] border p-3">
              <p className="text-muted-foreground text-xs">{k}</p>
              <p className="font-mono text-xl font-semibold tabular-nums">{v}</p>
            </div>
          ))}
        </section>
      )}

      {q.isPending ? (
        <ListSkeleton rows={4} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <h2 className="flex items-center gap-2 font-semibold" aria-live="polite">
            {q.isFetching && <Loader2 className="text-muted-foreground size-4 animate-spin" aria-hidden />}
            {by === 'ward' ? t('scorecard.heading_ward') : t('scorecard.heading_department')}
          </h2>
          <ul className="grid gap-2 sm:hidden" data-testid="score-cards">
            {rows.map((r) => (
              <RowCard key={r.id} r={r} name={nameOf(r)} />
            ))}
          </ul>
          <div className="bg-surface hidden overflow-x-auto rounded-[var(--radius-lg)] border sm:block">
            <Table data-testid="score-table">
              <TableHeader>
                <TableRow>
                  <TableHead>{by === 'ward' ? t('scorecard.by_ward') : t('scorecard.by_department')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_filed')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_open')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_resolved')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_median')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_sla')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_reopen')}</TableHead>
                  <TableHead className="text-end">{t('scorecard.col_appeal')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.id} className={cn(r.low_sample && 'text-muted-foreground')}>
                    <TableCell className="font-medium">
                      {nameOf(r)}
                      {r.zone && <span className="text-muted-foreground block text-xs">{r.zone}</span>}
                    </TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.n(r.total)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.n(r.open)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.n(r.resolved)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.median(r)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.pct(r.within_sla_pct)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.pct(r.reopen_rate_pct)}</TableCell>
                    <TableCell className="text-end font-mono tabular-nums">{c.pct(r.appeal_rate_pct)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-muted-foreground text-xs">{t('scorecard.legend')}</p>
        </>
      )}
    </PageTransition>
  );
}
