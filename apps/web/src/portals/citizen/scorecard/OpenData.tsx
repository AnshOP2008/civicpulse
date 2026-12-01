// Open data: every public complaint as CSV / GeoJSON and through the Open311 GeoReport v2 standard.
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Database, Download } from 'lucide-react';
import { Button } from '@/design/ui/button';
import { API_BASE } from '@/lib/api/client';
import { disasterApi, dk } from '@/lib/api/disaster';

export function OpenData() {
  const { t } = useTranslation('citizen');
  const q = useQuery({ queryKey: dk.openData, queryFn: ({ signal }) => disasterApi.openData(signal), staleTime: 600_000 });
  const link = (path: string) => `${API_BASE}${path.replace(/^\/api\/v1/, '')}`;
  return (
    <section id="open-data" className="bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4" data-testid="open-data">
      <h2 className="font-display inline-flex items-center gap-2 text-lg font-semibold">
        <Database className="text-primary size-5" aria-hidden />
        {t('dz.open_title')}
      </h2>
      <p className="text-sm">{t('dz.open_intro', { n: q.data?.total ?? '…' })}</p>
      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline" size="sm"><a href={link('/open-data/complaints.csv')} download><Download className="size-4" aria-hidden />CSV</a></Button>
        <Button asChild variant="outline" size="sm"><a href={link('/open-data/complaints.geojson')} download><Download className="size-4" aria-hidden />{'GeoJSON'}</a></Button>
        <Button asChild variant="outline" size="sm"><a href={link('/open311/v2/services.json')} target="_blank" rel="noreferrer">{'Open311 GeoReport v2'}</a></Button>
      </div>
      <p className="text-muted-foreground text-xs">{t('dz.open_privacy')}</p>
    </section>
  );
}
