// People who need help during a disaster ("I need help" requests): most vulnerable and longest-waiting first.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { LifeBuoy, MapPin, Phone } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { ToggleGroup, ToggleGroupItem } from '@/design/ui/toggle-group';
import { ErrorState, ListSkeleton, PageTransition } from '@/design/components';
import { errorMessage } from '@/lib/api/client';
import { disasterApi, dk, type HelpStatus } from '@/lib/api/disaster';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { GovEmpty } from '@/portals/gov-shared/components/GovEmpty';

const FILTERS = ['active', 'open', 'helping', 'safe'] as const;
const VULNERABLE = new Set(['elderly', 'child', 'pregnant', 'disabled', 'ill', 'alone']);
const TONE: Record<HelpStatus, string> = { open: 'bg-danger/12 text-danger', helping: 'bg-warning/15 text-warning', safe: 'bg-success/12 text-success' };

export default function HelpRequests() {
  const { t } = useTranslation('gov');
  const fmt = useLangFormat();
  const qc = useQueryClient();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('active');
  const q = useQuery({ queryKey: dk.staffHelp(), queryFn: ({ signal }) => disasterApi.staffHelp(undefined, signal), refetchInterval: 30_000 });
  const upd = useMutation({
    mutationFn: (v: { id: string; status: HelpStatus }) => disasterApi.updateHelp(v.id, { status: v.status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['jv', 'help'] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const items = (q.data?.items ?? []).filter((h) => (filter === 'active' ? h.status !== 'safe' : h.status === filter));
  return (
    <PageTransition className="mx-auto max-w-5xl space-y-4">
      <header className="space-y-1">
        <h1 className="font-display inline-flex items-center gap-2 text-2xl font-semibold">
          <LifeBuoy className="text-danger size-6" aria-hidden />
          {t('help.title')}
        </h1>
        <p className="text-muted-foreground text-sm">{t('help.subtitle')}</p>
      </header>
      {q.data && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="help-counts">
          {(['open', 'helping', 'safe'] as const).map((s) => (
            <div key={s} className="bg-surface rounded-[var(--radius-lg)] border p-3">
              <p className="text-muted-foreground text-xs">{t(`help.status.${s}`)}</p>
              <p className="font-display text-2xl font-semibold tabular">{q.data.counts[s]}</p>
            </div>
          ))}
          <div className="bg-danger/10 rounded-[var(--radius-lg)] border border-danger/40 p-3">
            <p className="text-danger text-xs">{t('help.vulnerable_waiting')}</p>
            <p className="font-display text-danger text-2xl font-semibold tabular">{q.data.vulnerable_waiting}</p>
          </div>
        </div>
      )}
      <ToggleGroup type="single" value={filter} onValueChange={(v) => v && setFilter(v as typeof filter)} variant="outline" aria-label={t('help.filter')}>
        {FILTERS.map((f) => <ToggleGroupItem key={f} value={f}>{t(`help.filter_${f}`)}</ToggleGroupItem>)}
      </ToggleGroup>
      {q.isPending ? <ListSkeleton /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : items.length === 0 ? (
        <GovEmpty title={t('help.empty')} />
      ) : (
        <ol className="space-y-2" data-testid="help-list">
          {items.map((h) => (
            <li key={h.id} className="bg-surface space-y-2 rounded-[var(--radius-lg)] border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {h.who.map((w) => (
                    <span key={w} className={cn('rounded-full px-2 py-0.5 text-xs font-semibold', VULNERABLE.has(w) ? 'bg-danger/12 text-danger' : 'bg-surface-2')}>
                      {t(`help.who.${w}`)}
                    </span>
                  ))}
                  {h.needs.map((n) => <span key={n} className="bg-surface-2 rounded-full px-2 py-0.5 text-xs">{t(`help.needs.${n}`)}</span>)}
                </div>
                <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-semibold', TONE[h.status])}>{t(`help.status.${h.status}`)}</span>
              </div>
              <p className="text-sm">
                <span className="font-medium">{h.name || t('help.anonymous')}</span>
                {' · '}{t('help.people', { count: h.people })}{' · '}{t('help.waiting', { time: fmt.relative(h.created_at) })}
                {h.urgency != null && <span className="text-muted-foreground"> · {t('help.urgency', { v: h.urgency })}</span>}
              </p>
              {h.note && <p className="bg-surface-2 rounded-[var(--radius-sm)] p-2 text-sm">{h.note}</p>}
              <div className="flex flex-wrap items-center gap-3 text-sm">
                {(h.place || h.lat != null) && (
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="size-4" aria-hidden />
                    {h.place}
                    {h.lat != null && (
                      <a className="text-primary underline-offset-2 hover:underline" target="_blank" rel="noreferrer"
                        href={`https://www.openstreetmap.org/?mlat=${h.lat}&mlon=${h.lng}#map=17/${h.lat}/${h.lng}`}>
                        {t('help.open_map')}
                      </a>
                    )}
                  </span>
                )}
                {h.phone && <a className="text-primary inline-flex items-center gap-1" href={`tel:${h.phone.replace(/\s/g, '')}`}><Phone className="size-4" aria-hidden />{h.phone}</a>}
              </div>
              <div className="flex flex-wrap gap-2">
                {h.status !== 'helping' && h.status !== 'safe' && (
                  <Button size="sm" onClick={() => upd.mutate({ id: h.id, status: 'helping' })} disabled={upd.isPending}>{t('help.mark_helping')}</Button>
                )}
                {h.status !== 'safe' && (
                  <Button size="sm" variant="outline" onClick={() => upd.mutate({ id: h.id, status: 'safe' })} disabled={upd.isPending}>{t('help.mark_safe')}</Button>
                )}
                {h.status === 'safe' && (
                  <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: h.id, status: 'open' })} disabled={upd.isPending}>{t('help.reopen')}</Button>
                )}
                {h.handled_by && <span className="text-muted-foreground self-center text-xs">{t('help.handled_by', { name: h.handled_by })}</span>}
              </div>
            </li>
          ))}
        </ol>
      )}
      {q.data && <p className="text-muted-foreground text-xs">{t('help.rule')}</p>}
    </PageTransition>
  );
}
