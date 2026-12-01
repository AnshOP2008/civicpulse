// One ward in detail: councillor, score and its parts, month-by-month complaints filed vs fixed, top problems and the
// oldest complaint still waiting.
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Hourglass, Map as MapIcon } from 'lucide-react';
import { Button } from '@/design/ui/button';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/design/ui/sheet';
import { ErrorState, ListSkeleton } from '@/design/components';
import { civicApi, civicKeys, type ScoreDays, type ScoreRow } from '@/lib/api/civic';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { GradeBadge, Person, ScoreBreakdown, TrendTag } from './parts';

export function WardSheet({
  row,
  days,
  rank,
  of,
  onOpenChange,
}: {
  row: ScoreRow | null;
  days: ScoreDays;
  rank: number | null;
  of: number;
  onOpenChange: (o: boolean) => void;
}) {
  const { t, i18n } = useTranslation('citizen');
  const { t: tc } = useTranslation('common');
  const fmt = useLangFormat();
  const q = useQuery({
    queryKey: civicKeys.wardScore(row?.id ?? '', days),
    queryFn: ({ signal }) => civicApi.wardScore(row!.id, days, signal),
    enabled: !!row,
    staleTime: 60_000,
  });
  const d = q.data;
  const monthName = (m: string) =>
    new Intl.DateTimeFormat(i18n.language.startsWith('hi') ? 'hi-IN' : 'en-IN', { month: 'short' }).format(
      new Date(`${m}-15T12:00:00+05:30`),
    );

  return (
    <Sheet open={!!row} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto p-0 sm:max-w-md" data-testid="ward-sheet">
        {row && (
          <>
            <SheetHeader className="border-b p-4">
              <SheetTitle className="font-display text-xl">{row.name.en}</SheetTitle>
              <SheetDescription>
                {row.zone ? t('scorecard.zone', { zone: row.zone }) : ''}
                {rank ? ` · ${t('scorecard.rank', { rank, of })}` : ''}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-5 p-4">
              {row.councillor && <Person name={row.councillor} role={t('scorecard.role_councillor')} />}
              <div className="flex flex-wrap items-center gap-2">
                <GradeBadge s={row} size="lg" />
                <TrendTag s={row} />
              </div>
              {q.isPending ? (
                <ListSkeleton rows={3} />
              ) : q.isError ? (
                <ErrorState error={q.error} onRetry={() => q.refetch()} />
              ) : (
                d && (
                  <>
                    <section className="space-y-2">
                      <h3 className="text-sm font-semibold">{t('scorecard.how_made')}</h3>
                      <ScoreBreakdown parts={d.score_parts} />
                    </section>

                    <section className="grid grid-cols-3 gap-2 text-center">
                      {(
                        [
                          [t('scorecard.col_filed'), fmt.number(d.total)],
                          [t('scorecard.col_fixed'), fmt.number(d.resolved)],
                          [t('scorecard.col_still_open'), fmt.number(d.open)],
                        ] as const
                      ).map(([k, v]) => (
                        <div key={k} className="bg-surface-2 rounded-[var(--radius-lg)] p-2">
                          <p className="text-muted-foreground text-xs">{k}</p>
                          <p className="font-display text-lg font-semibold tabular-nums">{v}</p>
                        </div>
                      ))}
                    </section>

                    {d.months.length > 0 && (
                      <section className="space-y-2">
                        <h3 className="text-sm font-semibold">{t('scorecard.by_month')}</h3>
                        <div className="h-48" data-testid="ward-months">
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart
                              data={d.months.map((m) => ({ ...m, label: monthName(m.month) }))}
                              margin={{ top: 4, right: 4, left: -24, bottom: 0 }}
                              barGap={2}
                            >
                              <CartesianGrid stroke="var(--border)" vertical={false} />
                              <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} tickLine={false} axisLine={false} />
                              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }} tickLine={false} axisLine={false} />
                              <Tooltip
                                cursor={{ fill: 'var(--surface-2)' }}
                                contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, fontSize: 12 }}
                              />
                              <Legend wrapperStyle={{ fontSize: 12 }} iconType="circle" iconSize={8} />
                              <Bar dataKey="filed" name={t('scorecard.col_filed')} fill="var(--accent)" radius={[4, 4, 0, 0]} maxBarSize={14} />
                              <Bar dataKey="fixed" name={t('scorecard.col_fixed')} fill="var(--primary)" radius={[4, 4, 0, 0]} maxBarSize={14} />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      </section>
                    )}

                    {d.top_problems.length > 0 && (
                      <section className="space-y-2">
                        <h3 className="text-sm font-semibold">{t('scorecard.top_problems')}</h3>
                        <ul className="space-y-1.5">
                          {d.top_problems.map((p) => (
                            <li key={p.department} className="flex items-center gap-2 text-sm">
                              <span className="min-w-0 flex-1 truncate">{tc(`departments.${p.department}`, { defaultValue: p.department })}</span>
                              <span className="bg-surface-2 rounded-full px-2 py-0.5 text-xs tabular-nums">
                                {t('scorecard.filed', { count: p.count })}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </section>
                    )}

                    {d.oldest_open_days != null && (
                      <p className="bg-warning/12 flex items-center gap-2 rounded-[var(--radius-lg)] p-3 text-sm" data-testid="oldest-open">
                        <Hourglass className="text-warning size-4 shrink-0" aria-hidden />
                        {t('scorecard.oldest_open', { count: d.oldest_open_days })}
                      </p>
                    )}

                    <Button asChild variant="outline" className="w-full">
                      <Link to="/app/map">
                        <MapIcon className="size-4" aria-hidden />
                        {t('scorecard.see_on_map')}
                      </Link>
                    </Button>
                  </>
                )
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
