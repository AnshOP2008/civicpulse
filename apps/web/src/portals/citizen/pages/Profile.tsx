// Profile: who you are, participation level and badges, your activity numbers, your home area (used for climate
// alerts), your posts and a shortcut to your complaints.
import { useState } from 'react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Award, FileText, Home, Loader2, LocateFixed, LogOut, Settings } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { Input } from '@/design/ui/input';
import { EmptyState, ErrorState, ListSkeleton, PageTransition, Skeleton } from '@/design/components';
import { errorMessage } from '@/lib/api/client';
import { api, qk } from '@/lib/api/endpoints';
import { useAuth } from '@/lib/auth/useAuth';
import { pickRecord } from '@/lib/localized';
import { cn } from '@/lib/utils';
import { initials, PostCard } from '../feed/PostCard';

function HomeArea() {
  const { t } = useTranslation('citizen');
  const { profile, refresh } = useAuth();
  const qc = useQueryClient();
  const [label, setLabel] = useState(profile?.home?.label ?? '');
  const [busy, setBusy] = useState(false);
  const save = useMutation({
    mutationFn: (p: { lat: number; lng: number }) => api.updateMe({ home_lat: p.lat, home_lng: p.lng, home_label: label.trim() || undefined }),
    onSuccess: async () => {
      await refresh();
      qc.invalidateQueries({ queryKey: qk.climate.all });
      toast.success(t('profile.home_saved'));
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const locate = () => {
    if (!navigator.geolocation) return toast.error(t('feed.no_gps'));
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setBusy(false);
        save.mutate({ lat: +p.coords.latitude.toFixed(4), lng: +p.coords.longitude.toFixed(4) });
      },
      () => {
        setBusy(false);
        toast.error(t('feed.no_gps'));
      },
      { timeout: 10_000 },
    );
  };
  const home = profile?.home;
  return (
    <section className="bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4">
      <h2 className="inline-flex items-center gap-2 font-semibold">
        <Home className="text-primary size-5" aria-hidden />
        {t('profile.home_title')}
      </h2>
      <p className="text-muted-foreground text-sm">
        {home ? t('profile.home_set', { label: home.label || `${home.lat.toFixed(3)}, ${home.lng.toFixed(3)}` }) : t('profile.home_default')}
      </p>
      <div className="flex flex-wrap gap-2">
        <Input className="max-w-xs" value={label} onChange={(e) => setLabel(e.target.value)} placeholder={t('profile.home_label')} maxLength={120} />
        <Button onClick={locate} disabled={busy || save.isPending}>
          {busy || save.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <LocateFixed className="size-4" aria-hidden />}
          {t('profile.home_use_gps')}
        </Button>
      </div>
    </section>
  );
}

export default function Profile() {
  const { t, i18n } = useTranslation('citizen');
  const { t: tc } = useTranslation('common');
  const { profile, signOut } = useAuth();
  const progress = useQuery({ queryKey: qk.progress, queryFn: ({ signal }) => api.progress(signal) });
  const posts = useQuery({
    queryKey: qk.feed.list({ filter: 'mine' }),
    queryFn: ({ signal }) => api.posts({ filter: 'mine', page_size: 20 }, signal),
  });
  if (!profile) return null;
  const p = progress.data;
  return (
    <PageTransition className="mx-auto max-w-3xl space-y-4">
      <section className="bg-surface flex flex-wrap items-center gap-4 rounded-[var(--radius-xl)] border p-5">
        <span className="bg-primary/15 text-primary grid size-16 place-items-center rounded-full text-xl font-semibold" aria-hidden>
          {initials(profile.name)}
        </span>
        <div className="min-w-0 flex-1">
          <h1 className="font-display truncate text-2xl font-semibold">{profile.name}</h1>
          <p className="text-muted-foreground text-sm">@{profile.username}</p>
        </div>
        <div className="flex gap-2">
          <Button asChild variant="outline" size="icon" aria-label={tc('nav.settings')}>
            <Link to="/app/settings">
              <Settings className="size-4" aria-hidden />
            </Link>
          </Button>
          <Button variant="outline" size="icon" onClick={() => signOut()} aria-label={tc('auth.sign_out')}>
            <LogOut className="size-4" aria-hidden />
          </Button>
        </div>
      </section>

      {progress.isPending ? (
        <Skeleton className="h-40" />
      ) : progress.isError ? (
        <ErrorState error={progress.error} onRetry={() => progress.refetch()} />
      ) : (
        <section className="bg-surface space-y-4 rounded-[var(--radius-xl)] border p-5" data-testid="progress">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <p className="text-muted-foreground text-xs">{t('profile.level', { n: p!.level.number })}</p>
              <p className="font-display text-xl font-semibold">{pickRecord(p!.level.name, i18n.language)}</p>
            </div>
            <p className="font-display text-3xl font-semibold tabular">
              {p!.total_points} <span className="text-muted-foreground text-sm font-normal">{t('profile.points')}</span>
            </p>
          </div>
          <div className="bg-surface-2 h-2 overflow-hidden rounded-full" role="progressbar" aria-valuenow={p!.level.progress_percent} aria-valuemin={0} aria-valuemax={100}>
            <div className="bg-primary h-full rounded-full" style={{ width: `${p!.level.progress_percent}%` }} />
          </div>
          {p!.level.next_threshold != null && (
            <p className="text-muted-foreground text-xs">{t('profile.next_level', { n: p!.level.next_threshold - p!.total_points })}</p>
          )}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(
              [
                ['posts', p!.stats.posts],
                ['solved_posts', p!.stats.solved_posts],
                ['likes_received', p!.stats.likes_received],
                ['comments', p!.stats.comments],
                ['complaints', p!.stats.complaints],
                ['complaints_resolved', p!.stats.complaints_resolved],
                ['likes_given', p!.stats.likes_given],
              ] as const
            ).map(([k, v]) => (
              <div key={k} className="bg-surface-2 rounded-[var(--radius-lg)] px-3 py-2">
                <p className="text-muted-foreground text-xs">{t(`profile.stats.${k}`)}</p>
                <p className="tabular text-lg font-semibold">{v}</p>
              </div>
            ))}
          </div>
          <div>
            <h2 className="mb-2 inline-flex items-center gap-2 font-semibold">
              <Award className="text-primary size-5" aria-hidden />
              {t('profile.badges')}
            </h2>
            <ul className="flex flex-wrap gap-2">
              {p!.badges.map((b) => (
                <li
                  key={b.id}
                  className={cn(
                    'rounded-full border px-3 py-1 text-sm',
                    b.earned ? 'bg-primary/12 text-primary border-transparent font-medium' : 'text-muted-foreground',
                  )}
                  title={`${b.current}/${b.target}`}
                >
                  {pickRecord(b.title, i18n.language)} {!b.earned && <span className="tabular text-xs">({b.current}/{b.target})</span>}
                </li>
              ))}
            </ul>
          </div>
          <p className="text-muted-foreground text-xs">{t('profile.points_basis')}</p>
        </section>
      )}

      <HomeArea />

      <Button asChild variant="outline" className="w-full justify-start">
        <Link to="/app/complaints">
          <FileText className="size-4" aria-hidden />
          {t('profile.my_complaints')}
        </Link>
      </Button>

      <section className="space-y-3">
        <h2 className="font-display text-lg font-semibold">{t('profile.my_posts')}</h2>
        {posts.isPending ? (
          <ListSkeleton rows={2} />
        ) : posts.isError ? (
          <ErrorState error={posts.error} onRetry={() => posts.refetch()} />
        ) : posts.data.items.length === 0 ? (
          <EmptyState icon={FileText} title={t('profile.no_posts')} description={t('profile.no_posts_body')} />
        ) : (
          posts.data.items.map((x) => <PostCard key={x.id} post={x} />)
        )}
      </section>
    </PageTransition>
  );
}
