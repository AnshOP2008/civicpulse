// Building blocks for the city & ward scorecard: grade badge, score ring, trend tag, official chip, score breakdown.
// Grades always come with a label (never colour alone).
import { useTranslation } from 'react-i18next';
import { ArrowDownRight, ArrowRight, ArrowUpRight } from 'lucide-react';
import type { ScoreGrade, ScoreParts, Scored } from '@/lib/api/civic';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';

export const GRADE_TEXT: Record<ScoreGrade, string> = {
  good: 'text-success',
  average: 'text-warning',
  attention: 'text-danger',
};
const GRADE_BG: Record<ScoreGrade, string> = {
  good: 'bg-success/12',
  average: 'bg-warning/15',
  attention: 'bg-danger/12',
};
const GRADE_DOT: Record<ScoreGrade, string> = {
  good: 'bg-success',
  average: 'bg-warning',
  attention: 'bg-danger',
};
const GRADE_STROKE: Record<ScoreGrade, string> = {
  good: 'var(--success)',
  average: 'var(--warning)',
  attention: 'var(--danger)',
};

/** "77 · Average" pill; "Not enough complaints yet" when there is no score. */
export function GradeBadge({
  s,
  size = 'md',
  short,
}: {
  s: Pick<Scored, 'score' | 'grade'>;
  size?: 'md' | 'lg';
  /** Hide the grade word on phones (used where a heading already says it). */
  short?: boolean;
}) {
  const { t } = useTranslation('citizen');
  if (s.score == null || !s.grade)
    return <span className="text-muted-foreground text-xs">{t('scorecard.no_score')}</span>;
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1.5 rounded-full font-semibold whitespace-nowrap',
        GRADE_BG[s.grade],
        size === 'lg' ? 'px-3 py-1 text-sm' : 'px-2 py-0.5 text-xs',
      )}
      data-testid="grade-badge"
      data-grade={s.grade}
    >
      <span className={cn('size-2 rounded-full', GRADE_DOT[s.grade])} aria-hidden />
      <span className="tabular-nums">{s.score}</span>
      <span className={cn('text-text/80 font-medium', short && 'hidden md:inline')}>· {t(`scorecard.grade_${s.grade}`)}</span>
    </span>
  );
}

/** Big score with a ring showing it out of 100. */
export function ScoreRing({ s, className }: { s: Pick<Scored, 'score' | 'grade'>; className?: string }) {
  const { t } = useTranslation('citizen');
  const r = 42;
  const len = 2 * Math.PI * r;
  const v = s.score ?? 0;
  return (
    <div className={cn('relative grid size-28 shrink-0 place-items-center', className)} aria-label={t('scorecard.score_of', { score: s.score ?? '–' })}>
      <svg viewBox="0 0 100 100" className="absolute inset-0 -rotate-90" aria-hidden>
        <circle cx="50" cy="50" r={r} fill="none" stroke="var(--border)" strokeWidth="8" />
        {s.grade && (
          <circle
            cx="50"
            cy="50"
            r={r}
            fill="none"
            stroke={GRADE_STROKE[s.grade]}
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={`${(len * v) / 100} ${len}`}
          />
        )}
      </svg>
      <div className="text-center leading-none">
        <span className="font-display text-3xl font-semibold tabular-nums">{s.score ?? '–'}</span>
        <span className="text-muted-foreground block text-[11px]">/ 100</span>
      </div>
    </div>
  );
}

/** ↑ +43 / ↓ −21 / → steady, against the period before. */
export function TrendTag({ s }: { s: Pick<Scored, 'trend' | 'score' | 'prev_score'> }) {
  const { t } = useTranslation('citizen');
  if (!s.trend || s.score == null || s.prev_score == null) return null;
  const d = s.score - s.prev_score;
  const Icon = s.trend === 'up' ? ArrowUpRight : s.trend === 'down' ? ArrowDownRight : ArrowRight;
  return (
    <span
      className="text-muted-foreground inline-flex items-center gap-0.5 text-xs whitespace-nowrap"
      title={t('scorecard.trend_title', { prev: s.prev_score })}
      data-testid="trend"
      data-trend={s.trend}
    >
      <Icon
        className={cn('size-3.5', s.trend === 'up' ? 'text-success' : s.trend === 'down' ? 'text-danger' : '')}
        aria-hidden
      />
      {s.trend === 'same' ? t('scorecard.trend_same') : t(`scorecard.trend_${s.trend}`, { n: Math.abs(d) })}
    </span>
  );
}

export const initialsOf = (name: string) =>
  name
    .split(/\s+/)
    .filter((w) => /^[A-Za-z]/.test(w))
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join('');

/** Initials avatar + name + role (no photos: names are made up). */
export function Person({ name, role, compact }: { name: string; role: string; compact?: boolean }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <span
        className={cn(
          'bg-primary/12 text-primary grid shrink-0 place-items-center rounded-full font-semibold',
          compact ? 'size-8 text-xs' : 'size-10 text-sm',
        )}
        aria-hidden
      >
        {initialsOf(name)}
      </span>
      <div className="min-w-0">
        <p className={cn('truncate font-medium', compact && 'text-sm')}>{name}</p>
        <p className="text-muted-foreground truncate text-xs">{role}</p>
      </div>
    </div>
  );
}

const PART_WEIGHTS: [keyof ScoreParts, number][] = [
  ['fixed', 40],
  ['on_time', 35],
  ['speed', 15],
  ['stays_fixed', 10],
];

/** The four parts of the score as bars, each with its weight. */
export function ScoreBreakdown({ parts }: { parts: ScoreParts | null }) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  if (!parts) return <p className="text-muted-foreground text-sm">{t('scorecard.no_score_long')}</p>;
  return (
    <ul className="space-y-2.5" data-testid="score-breakdown">
      {PART_WEIGHTS.map(([k, w]) => (
        <li key={k} className="space-y-1">
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span>
              {t(`scorecard.part_${k}`)} <span className="text-muted-foreground text-xs">· {w}%</span>
            </span>
            <span className="font-medium tabular-nums">{fmt.percent(parts[k])}</span>
          </div>
          <div className="bg-surface-2 h-2 overflow-hidden rounded-full">
            <div className="bg-primary h-full rounded-full" style={{ width: `${Math.max(2, parts[k])}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
