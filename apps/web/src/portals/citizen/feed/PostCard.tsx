// One community post: author, kind/status chips, text, photos, place, like (optimistic) and comment count.
import { useState } from 'react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { CircleCheckBig, Flag, Heart, MapPin, MessageCircle, Megaphone } from 'lucide-react';
import { toast } from 'sonner';
import type { Post } from '@contracts/types';
import { errorMessage, mediaUrl } from '@/lib/api/client';
import { api, qk } from '@/lib/api/endpoints';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { TranslateBar } from '../components/TranslateBar';

export function initials(name: string) {
  return name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
}

export function KindChip({ post }: { post: Pick<Post, 'kind' | 'status'> }) {
  const { t } = useTranslation('citizen');
  const solved = post.kind === 'solved' || post.status === 'solved';
  const Icon = solved ? CircleCheckBig : post.kind === 'flagged' ? Flag : Megaphone;
  const key = solved
    ? 'solved'
    : post.kind === 'flagged'
      ? post.status === 'in_progress'
        ? 'in_progress'
        : 'flagged'
      : 'update';
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold',
        key === 'solved' && 'bg-success/12 text-success',
        key === 'flagged' && 'bg-warning/15 text-warning',
        key === 'in_progress' && 'bg-signal/12 text-signal',
        key === 'update' && 'bg-primary/12 text-primary',
      )}
      data-testid="post-kind"
    >
      <Icon className="size-3.5" aria-hidden />
      {t(`feed.kind.${key}`)}
    </span>
  );
}

export function useLike(post: Post) {
  const qc = useQueryClient();
  const [state, setState] = useState({ liked: post.liked, count: post.like_count });
  const m = useMutation({
    mutationFn: () => api.toggleLike(post.id),
    onMutate: () => setState((s) => ({ liked: !s.liked, count: s.count + (s.liked ? -1 : 1) })),
    onSuccess: (r) => {
      setState({ liked: r.liked, count: r.like_count });
      qc.invalidateQueries({ queryKey: qk.feed.all });
    },
    onError: (e) => {
      setState({ liked: post.liked, count: post.like_count });
      toast.error(errorMessage(e));
    },
  });
  return { ...state, toggle: () => m.mutate(), pending: m.isPending };
}

export function LikeButton({ post }: { post: Post }) {
  const { t } = useTranslation('citizen');
  const like = useLike(post);
  return (
    <button
      type="button"
      onClick={like.toggle}
      aria-pressed={like.liked}
      aria-label={like.liked ? t('feed.unlike') : t('feed.like')}
      className={cn(
        'jv-press inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-sm font-medium transition-colors',
        like.liked ? 'text-danger bg-danger/10' : 'text-muted-foreground hover:bg-surface-2',
      )}
      data-testid="like-button"
    >
      <Heart className={cn('size-4', like.liked && 'fill-current')} aria-hidden />
      <span className="tabular">{like.count}</span>
    </button>
  );
}

export function PostPhotos({ post, large = false }: { post: Post; large?: boolean }) {
  const { t } = useTranslation('citizen');
  if (!post.photos.length) return null;
  const one = post.photos.length === 1;
  return (
    <div
      className={cn(
        'grid gap-1 overflow-hidden rounded-[var(--radius-lg)]',
        one ? 'grid-cols-1' : 'grid-cols-2',
      )}
    >
      {post.photos.map((m) => (
        <img
          key={m.id}
          src={mediaUrl(m.url)}
          alt={t('feed.photo_alt')}
          loading="lazy"
          className={cn(
            'w-full bg-surface-2 object-cover',
            one ? (large ? 'max-h-[28rem]' : 'max-h-80') : 'aspect-square',
          )}
        />
      ))}
    </div>
  );
}

export function PostCard({ post }: { post: Post }) {
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const place = post.location?.place;
  return (
    <article className="bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4" data-testid="post-card">
      <header className="flex items-start gap-3">
        <span
          className="bg-primary/15 text-primary grid size-10 shrink-0 place-items-center rounded-full text-sm font-semibold"
          aria-hidden
        >
          {initials(post.author.name)}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{post.author.name}</p>
          <p className="text-muted-foreground text-xs">
            {post.author.username ? `@${post.author.username} · ` : ''}
            {fmt.relative(post.created_at)}
          </p>
        </div>
        <KindChip post={post} />
      </header>
      <Link to={`/app/posts/${post.id}`} className="block space-y-3">
        <p className="whitespace-pre-line" lang={post.language} dir="auto">
          {post.text}
        </p>
        <PostPhotos post={post} />
      </Link>
      <TranslateBar text={post.text} />
      <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="bg-surface-2 rounded-full px-2 py-0.5">
          {t(`feed.categories.${post.category}`, { defaultValue: post.category })}
        </span>
        {place && (
          <span className="inline-flex items-center gap-1">
            <MapPin className="size-3.5" aria-hidden />
            {place}
          </span>
        )}
        {post.grievance_id && (
          <Link
            to={`/app/complaints/${post.grievance_id}`}
            className="text-primary underline-offset-2 hover:underline"
          >
            {t('feed.linked_complaint', { id: post.grievance_id })}
          </Link>
        )}
      </div>
      <footer className="flex items-center gap-1 border-t pt-2">
        <LikeButton post={post} />
        <Link
          to={`/app/posts/${post.id}#comments`}
          className="text-muted-foreground hover:bg-surface-2 inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-sm font-medium"
          aria-label={t('feed.comments_count', { count: post.comment_count })}
        >
          <MessageCircle className="size-4" aria-hidden />
          <span className="tabular">{post.comment_count}</span>
        </Link>
      </footer>
    </article>
  );
}
