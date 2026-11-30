// On the free hosted demo some features run in a reduced form (512 MB of memory). This note says so on the screens
// that are affected, with an (i) that explains why and how to run the full version. Shows nothing on a full install.
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Info } from 'lucide-react';
import { Popover, PopoverContent, PopoverTrigger } from '@/design/ui/popover';
import { api, qk } from '@/lib/api/endpoints';
import { cn } from '@/lib/utils';

type Limit = 'routing' | 'speech';

export function DemoLimitNote({ features, className }: { features: Limit[]; className?: string }) {
  const { t } = useTranslation('citizen');
  const q = useQuery({ queryKey: qk.deployment, queryFn: ({ signal }) => api.deployment(signal), staleTime: Infinity, retry: false });
  const hit = features.filter((f) => q.data?.limits.includes(f));
  if (!q.data?.light || hit.length === 0) return null;
  return (
    <div
      className={cn('border-border bg-surface-2 text-muted-foreground flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs', className)}
      data-testid="demo-limit-note"
    >
      <span className="min-w-0 flex-1">
        <span className="text-foreground font-medium">{t('demo_limit.prefix')}:</span> {hit.map((f) => t(`demo_limit.short_${f}`)).join(' · ')}
      </span>
      <Popover>
        <PopoverTrigger asChild>
          <button
            type="button"
            className="text-foreground hover:bg-surface inline-flex size-6 shrink-0 items-center justify-center rounded-full"
            aria-label={t('demo_limit.why')}
          >
            <Info className="size-4" aria-hidden />
          </button>
        </PopoverTrigger>
        <PopoverContent className="w-80 space-y-2 text-sm" align="end">
          <p className="font-medium">{t('demo_limit.title')}</p>
          {hit.map((f) => (
            <p key={f}>{t(`demo_limit.long_${f}`)}</p>
          ))}
          <p>{t('demo_limit.run_local')}</p>
          <a className="text-primary font-medium underline underline-offset-4" href={q.data.repo_url} target="_blank" rel="noreferrer">
            {t('demo_limit.readme')}
          </a>
        </PopoverContent>
      </Popover>
    </div>
  );
}
