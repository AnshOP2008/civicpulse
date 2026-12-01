// Community feed (home): share a problem you flagged or solved, see what neighbours report, filter by kind,
// category or distance. A compact climate strip on top links to the full Climate page.
import { useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { RainBanner } from '../climate/RainBanner';
import { useTranslation } from 'react-i18next';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { CloudSun, Loader2, Map as MapIcon, Mic, Newspaper, Wind } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { EmptyState, ErrorState, ListSkeleton, PageTransition } from '@/design/components';
import { api, qk, type PostsQuery } from '@/lib/api/endpoints';
import { useAuth } from '@/lib/auth/useAuth';
import { pickRecord } from '@/lib/localized';
import { cn } from '@/lib/utils';
import { PostCard } from '../feed/PostCard';
import { PostComposer } from '../feed/PostComposer';

const FILTERS: NonNullable<PostsQuery['filter']>[] = ['all', 'flagged', 'solved', 'near', 'mine'];
const PAGE = 10;

function ClimateStrip() {
  const { t, i18n } = useTranslation('citizen');
  const q = useQuery({ queryKey: qk.climate.summary({}), queryFn: ({ signal }) => api.climate({}, signal), staleTime: 300_000 });
  const w = q.data?.weather;
  const a = q.data?.air;
  const warnings = q.data?.warnings ?? [];
  return (
    <Link
      to="/app/climate"
      className="bg-surface hover:border-primary/50 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-[var(--radius-xl)] border px-4 py-3 text-sm"
      data-testid="climate-strip"
    >
      <span className="inline-flex items-center gap-2 font-medium">
        <CloudSun className="text-primary size-5" aria-hidden />
        {q.data?.location.label ?? t('climate.your_area')}
      </span>
      {q.isPending ? (
        <span className="text-muted-foreground">{t('climate.loading')}</span>
      ) : (
        <>
          <span>
            {w?.available ? `${Math.round(w.current.temperature_c ?? 0)}°C · ${pickRecord(w.current.weather, i18n.language)}` : t('climate.weather_unavailable')}
          </span>
          <span className="inline-flex items-center gap-1">
            <Wind className="size-4" aria-hidden />
            {a?.available && a.current.us_aqi != null
              ? `AQI ${a.current.us_aqi} · ${pickRecord(a.current.band?.label, i18n.language)}`
              : t('climate.air_unavailable')}
          </span>
          {warnings.length > 0 && (
            <span className="bg-warning/15 text-warning rounded-full px-2 py-0.5 text-xs font-semibold">
              {t('climate.warning_count', { count: warnings.length })}
            </span>
          )}
        </>
      )}
    </Link>
  );
}

export default function Feed() {
  const { t } = useTranslation('citizen');
  const { profile } = useAuth();
  // "Make a post" in the side menu links here with ?compose=1: open the post box straight away.
  const [params] = useSearchParams();
  const { key: navKey } = useLocation();
  const compose = params.get('compose') === '1';
  const [filter, setFilter] = useState<NonNullable<PostsQuery['filter']>>('all');
  const [here, setHere] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const query: PostsQuery = filter === 'near' && here ? { filter, ...here } : { filter };
  const enabled = filter !== 'near' || !!here;
  const q = useInfiniteQuery({
    queryKey: qk.feed.list(query),
    queryFn: ({ pageParam, signal }) => api.posts({ ...query, page: pageParam, page_size: PAGE }, signal),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : undefined),
    enabled,
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];

  const pick = (f: NonNullable<PostsQuery['filter']>) => {
    setFilter(f);
    if (f === 'near' && !here) {
      const home = profile?.home;
      if (home) return setHere({ lat: home.lat, lng: home.lng });
      if (!navigator.geolocation) return toast.error(t('feed.no_gps'));
      setLocating(true);
      navigator.geolocation.getCurrentPosition(
        (p) => {
          setHere({ lat: p.coords.latitude, lng: p.coords.longitude });
          setLocating(false);
        },
        () => {
          setLocating(false);
          toast.error(t('feed.no_gps'));
        },
        { timeout: 10_000 },
      );
    }
  };

  return (
    <PageTransition className="mx-auto max-w-2xl space-y-4">
      <RainBanner />
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="font-display text-2xl font-semibold">{t('feed.title')}</h1>
          <p className="text-muted-foreground text-sm">{t('feed.subtitle')}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" className="rounded-full">
            <Link to="/app/map" data-testid="feed-map-link">
              <MapIcon className="size-4" aria-hidden />
              {t('civicmap.feed_link')}
            </Link>
          </Button>
          <Button asChild variant="outline" className="rounded-full">
            <Link to="/app/report">
              <Mic className="size-4" aria-hidden />
              {t('feed.report_cta')}
            </Link>
          </Button>
        </div>
      </div>
      <ClimateStrip />
      <PostComposer key={compose ? navKey : 'feed'} initialOpen={compose} />
      <div className="flex flex-wrap gap-2" role="tablist" aria-label={t('feed.filters')}>
        {FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            role="tab"
            aria-selected={filter === f}
            onClick={() => pick(f)}
            className={cn(
              'min-h-9 rounded-full border px-4 text-sm font-medium transition-colors',
              filter === f ? 'bg-primary text-primary-foreground border-transparent' : 'hover:bg-surface-2',
            )}
            data-testid={`filter-${f}`}
          >
            {t(`feed.filter.${f}`)}
          </button>
        ))}
      </div>
      {locating ? (
        <p className="text-muted-foreground inline-flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          {t('feed.locating')}
        </p>
      ) : !enabled ? (
        <EmptyState icon={Newspaper} title={t('feed.near_needs_location')} description={t('feed.near_hint')} />
      ) : q.isPending ? (
        <ListSkeleton rows={3} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState icon={Newspaper} title={t('feed.empty_title')} description={t('feed.empty_body')} />
      ) : (
        <div className="space-y-4" data-testid="feed-list">
          {items.map((p) => (
            <PostCard key={p.id} post={p} />
          ))}
          {q.hasNextPage && (
            <Button variant="outline" className="w-full" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>
              {q.isFetchingNextPage && <Loader2 className="size-4 animate-spin" aria-hidden />}
              {t('feed.load_more')}
            </Button>
          )}
        </div>
      )}
    </PageTransition>
  );
}
