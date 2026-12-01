// Rain pre-alert: when rain is forecast, which localities to clear drains in first (officers, Command Center).
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { CloudRain } from 'lucide-react';
import { Skeleton } from '@/design/components';
import { disasterApi, dk, pick4 } from '@/lib/api/disaster';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';

const TONE = { high: 'bg-danger/12 text-danger', medium: 'bg-warning/15 text-warning', low: 'bg-success/12 text-success' };

export function RainPrealert({ limit = 5 }: { limit?: number }) {
  const { t, i18n } = useTranslation('gov');
  const fmt = useLangFormat();
  const q = useQuery({ queryKey: dk.prealert, queryFn: ({ signal }) => disasterApi.prealert(signal), staleTime: 600_000 });
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.isError) return null;
  const d = q.data;
  const fc = d.forecast;
  return (
    <section className={cn('bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4', d.active && 'border-warning/60')} data-testid="rain-prealert">
      <header className="space-y-1">
        <h2 className="font-display inline-flex items-center gap-2 text-lg font-semibold">
          <CloudRain className="text-primary size-5" aria-hidden />
          {t('prealert.title')}
        </h2>
        <p className={cn('text-sm', d.active ? 'text-warning font-medium' : 'text-muted-foreground')}>
          {d.active
            ? t('prealert.active', { date: fc.date ? fmt.date(fc.date) : '', mm: (fc.rain_mm ?? 0).toFixed(0) })
            : fc.available
              ? t('prealert.quiet', { mm: (fc.rain_mm ?? 0).toFixed(0), t: d.threshold_mm })
              : t('prealert.no_forecast')}
        </p>
      </header>
      <ol className="space-y-2">
        {d.localities.slice(0, limit).map((x, i) => (
          <li key={x.id} className="bg-surface-2 rounded-[var(--radius-lg)] p-2.5 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">{i + 1}. {x.name} <span className="text-muted-foreground text-xs">· {x.zone}</span></span>
              <span className={cn('rounded-full px-2 py-0.5 text-xs font-semibold', TONE[x.risk_level])}>{t(`prealert.risk_${x.risk_level}`)}</span>
            </div>
            <p className="text-muted-foreground mt-1 text-xs">{pick4(x.action, i18n.language)}</p>
          </li>
        ))}
      </ol>
      <p className="text-muted-foreground text-xs">{t('prealert.basis', { risk: Math.round(d.weights.risk * 100), open: Math.round(d.weights.open * 100), km: d.open_radius_km })}</p>
    </section>
  );
}
