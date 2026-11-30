// "N people reported this": everyone in the complaint's location/time cluster (same category, within 200 m of the
// first report, filed within 14 days of it), counted on the server (GET /grievances/:id/cluster).
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Users } from 'lucide-react';
import { civicApi, civicKeys } from '@/lib/api/civic';
import { cn } from '@/lib/utils';

export function ClusterReports({ id, className }: { id: string; className?: string }) {
  const { t } = useTranslation('citizen');
  const q = useQuery({
    queryKey: civicKeys.cluster(id),
    queryFn: ({ signal }) => civicApi.cluster(id, signal),
    staleTime: 30_000,
    retry: false,
  });
  if (!q.data) return null;
  const { people, complaints } = q.data;
  return (
    <p
      className={cn('text-muted-foreground inline-flex flex-wrap items-center gap-1.5 text-sm', className)}
      data-testid="cluster-reports"
    >
      <Users className="size-4 shrink-0" aria-hidden />
      <span className="text-text font-medium">
        {t('cluster.people', { count: people })}
      </span>
      {complaints > 1 && (
        <span>{t('cluster.complaints', { count: complaints })}</span>
      )}
    </p>
  );
}
