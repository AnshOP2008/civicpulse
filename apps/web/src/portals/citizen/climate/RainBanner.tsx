// "Rain expected — report blocked drains now": shown on the Feed and Report screens while heavy rain is forecast
// (IMD heavy-rain day or an intense hour in the next 48 h) at the citizen's home. Dismissible per rain event.
import { useState } from 'react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { CloudRainWind, X } from 'lucide-react';
import { api, qk } from '@/lib/api/endpoints';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';

const KEY = 'jv-rain-banner-dismissed';

function dismissed(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function RainBanner({ showCta = true, className }: { showCta?: boolean; className?: string }) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const q = useQuery({ queryKey: qk.climate.rainOutlook(), queryFn: ({ signal }) => api.rainOutlook({}, signal), staleTime: 900_000, retry: false });
  const [hidden, setHidden] = useState<string | null>(dismissed);
  const ev = q.data?.heavy_rain_expected ? q.data.event : null;
  if (!ev || hidden === ev.date) return null;
  const mm = ev.rain_mm != null ? ` (${Math.round(ev.rain_mm)} mm)` : '';
  const close = () => {
    try {
      localStorage.setItem(KEY, ev.date);
    } catch {
      /* private mode: hide for this visit only */
    }
    setHidden(ev.date);
  };
  return (
    <aside
      className={cn('border-signal/40 bg-signal/10 flex items-start gap-3 rounded-[var(--radius-xl)] border p-3', className)}
      role="status"
      data-testid="rain-banner"
    >
      <CloudRainWind className="text-signal mt-0.5 size-5 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="font-semibold">{t('climate.rain_banner_title')}</p>
        <p className="text-sm">{t('climate.rain_banner_body', { date: fmt.date(ev.date), mm })}</p>
        {showCta && (
          <Link to="/app/report" className="text-primary inline-block text-sm font-medium underline-offset-2 hover:underline">
            {t('climate.rain_banner_cta')}
          </Link>
        )}
      </div>
      <button
        type="button"
        onClick={close}
        className="text-muted-foreground hover:text-text -m-1 grid size-9 shrink-0 place-items-center rounded-full"
        aria-label={t('climate.rain_banner_dismiss')}
      >
        <X className="size-4" aria-hidden />
      </button>
    </aside>
  );
}
