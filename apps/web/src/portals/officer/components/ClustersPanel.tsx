// Officer view of location/time clusters (GET /officer/clusters): complaints of one department within 200 m of the
// first report and filed within 14 days of it are shown as ONE row with the number of people who reported it.
// "Merge into first report" uses the existing bulk merge (#40); resolving the first report then notifies everyone
// in the cluster (server side, pipeline/clusters.py).
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Combine, Users } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { DepartmentBadge } from '@/design/components';
import { errorMessage } from '@/lib/api/client';
import { api, qk } from '@/lib/api/endpoints';
import { civicApi, civicKeys, type OfficerCluster } from '@/lib/api/civic';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { pickLocalized } from '@/lib/localized';
import { GovStatusChip } from '@/portals/gov-shared/components/GovStatusChip';

function ClusterRow({ c }: { c: OfficerCluster }) {
  const { t, i18n } = useTranslation('gov');
  const fmt = useLangFormat();
  const qc = useQueryClient();
  const title = pickLocalized(c.title, i18n.language);
  const merge = useMutation({
    mutationFn: () =>
      api.bulk({ ids: [c.primary_id, ...c.unmerged_ids], action: 'merge', payload: { parent_id: c.primary_id } }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: qk.officer.all });
      qc.invalidateQueries({ queryKey: civicKeys.officerClusters() });
      toast.success(t('clusters.merged', { count: r.updated }));
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <li className="bg-surface flex flex-col gap-2 rounded-[var(--radius-lg)] border p-3" data-testid="cluster-row">
      <div className="flex items-center gap-1.5">
        <DepartmentBadge department={c.category} size="sm" />
        <GovStatusChip status={c.status} className="ms-auto" />
      </div>
      <Link
        to={`/officer/case/${c.primary_id}`}
        className="line-clamp-2 text-sm font-semibold hover:underline"
        lang={title.lang}
        dir={title.dir}
      >
        {title.text}
      </Link>
      <p className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="text-text inline-flex items-center gap-1 font-semibold">
          <Users className="size-3.5" aria-hidden />
          {t('clusters.people', { count: c.people })}
        </span>
        <span>{t('clusters.complaints', { count: c.complaints })}</span>
        <span>{t('clusters.span', { from: fmt.date(c.first_at), to: fmt.date(c.last_at) })}</span>
      </p>
      <p className="flex flex-wrap gap-1 font-mono text-[11px]">
        {c.member_ids.map((id) => (
          <Link key={id} to={`/officer/case/${id}`} className="bg-surface-2 rounded px-1.5 py-0.5 hover:underline">
            {id}
          </Link>
        ))}
      </p>
      {c.unmerged_ids.length > 0 && (
        <Button
          variant="outline"
          size="sm"
          className="mt-auto min-h-11 md:min-h-9"
          disabled={merge.isPending}
          onClick={() => merge.mutate()}
          data-testid="cluster-merge"
        >
          <Combine className="size-4" aria-hidden />
          {t('clusters.merge', { count: c.unmerged_ids.length })}
        </Button>
      )}
    </li>
  );
}

export function ClustersPanel() {
  const { t } = useTranslation('gov');
  const q = useQuery({
    queryKey: civicKeys.officerClusters(),
    queryFn: ({ signal }) => civicApi.officerClusters({}, signal),
  });
  if (!q.data || q.data.length === 0) return null;
  return (
    <section className="space-y-2" aria-labelledby="clusters-title" data-testid="clusters-panel">
      <div>
        <h2 id="clusters-title" className="font-display text-lg font-semibold">
          {t('clusters.title')}
        </h2>
        <p className="text-muted-foreground text-xs">{t('clusters.hint')}</p>
      </div>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {q.data.map((c) => (
          <ClusterRow key={c.primary_id} c={c} />
        ))}
      </ul>
    </section>
  );
}
