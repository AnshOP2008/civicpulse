// Shared building blocks of the Climate page.
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { ExternalLink, Info } from 'lucide-react';
import { Popover, PopoverContent, PopoverTrigger } from '@/design/ui/popover';
import { cn } from '@/lib/utils';

export function Section({ id, title, icon: Icon, source, info, children, className }: {
  id?: string; title: string; icon: typeof Info; source?: string; info?: ReactNode; children: ReactNode; className?: string;
}) {
  const { t } = useTranslation('citizen');
  return (
    <section id={id} className={cn('bg-surface min-w-0 space-y-3 rounded-[var(--radius-xl)] border p-4 md:p-5', className)}>
      <header className="flex items-center justify-between gap-2">
        <h2 className="font-display inline-flex items-center gap-2 text-lg font-semibold">
          <Icon className="text-primary size-5" aria-hidden />
          {title}
        </h2>
        <span className="flex shrink-0 items-center gap-2">
          {source && (
            <a href={source} target="_blank" rel="noreferrer" className="text-muted-foreground inline-flex items-center gap-1 text-xs hover:underline">
              {t('climate.source')}
              <ExternalLink className="size-3" aria-hidden />
            </a>
          )}
          {info && <InfoButton>{info}</InfoButton>}
        </span>
      </header>
      {children}
    </section>
  );
}

export function Unavailable({ text }: { text?: string }) {
  const { t } = useTranslation('citizen');
  return (
    <p className="text-muted-foreground bg-surface-2 rounded-[var(--radius-lg)] p-3 text-sm" role="status">
      {text || t('climate.unavailable')}
    </p>
  );
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="bg-surface-2 rounded-[var(--radius-lg)] px-3 py-2">
      <p className="text-muted-foreground text-xs">{label}</p>
      <p className="tabular font-semibold whitespace-nowrap">{value}</p>
    </div>
  );
}

/** Small (i) button: technical details live here instead of on the main screen. */
export function InfoButton({ children, label }: { children: ReactNode; label?: string }) {
  const { t } = useTranslation('citizen');
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground hover:bg-surface-2 inline-flex size-7 items-center justify-center rounded-full"
          aria-label={label ?? t('climate.how_it_works')}
        >
          <Info className="size-4" aria-hidden />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[70vh] w-80 space-y-2 overflow-y-auto text-sm">
        {children}
      </PopoverContent>
    </Popover>
  );
}
