// A post with its comments. The author can move it through open → in progress → solved, or remove it.
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Loader2, MapPin, Send, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import type { PostStatus } from '@contracts/types';
import { Button } from '@/design/ui/button';
import { Textarea } from '@/design/ui/textarea';
import { ErrorState, PageSkeleton, PageTransition } from '@/design/components';
import { errorMessage } from '@/lib/api/client';
import { api, qk } from '@/lib/api/endpoints';
import { useLangFormat } from '@/lib/i18n/useLangFormat';
import { cn } from '@/lib/utils';
import { initials, KindChip, LikeButton, PostPhotos } from '../feed/PostCard';
import { TranslateBar } from '../components/TranslateBar';

const STATUSES: PostStatus[] = ['open', 'in_progress', 'solved'];

export default function PostDetail() {
  const { id = '' } = useParams();
  const { t } = useTranslation('citizen');
  const fmt = useLangFormat();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [text, setText] = useState('');
  const q = useQuery({ queryKey: qk.feed.post(id), queryFn: ({ signal }) => api.post(id, signal) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: qk.feed.all });
  };
  const comment = useMutation({
    mutationFn: () => api.addComment(id, text.trim()),
    onSuccess: () => {
      setText('');
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const status = useMutation({
    mutationFn: (s: PostStatus) => api.setPostStatus(id, s),
    onSuccess: () => {
      toast.success(t('feed.status_saved'));
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.deletePost(id),
    onSuccess: () => {
      refresh();
      navigate('/app', { replace: true });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const removeComment = useMutation({
    mutationFn: (cid: string) => api.deleteComment(cid),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (text.trim()) comment.mutate();
  };

  return (
    <PageTransition className="mx-auto max-w-2xl space-y-4">
      <Link
        to="/app"
        className="text-muted-foreground inline-flex items-center gap-1 text-sm hover:underline"
      >
        <ArrowLeft className="rtl-flip size-4" aria-hidden />
        {t('feed.back')}
      </Link>
      <article className="bg-surface space-y-4 rounded-[var(--radius-xl)] border p-5">
        <header className="flex items-start gap-3">
          <span
            className="bg-primary/15 text-primary grid size-11 shrink-0 place-items-center rounded-full font-semibold"
            aria-hidden
          >
            {initials(p.author.name)}
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{p.author.name}</p>
            <p className="text-muted-foreground text-xs">
              {p.author.username ? `@${p.author.username} · ` : ''}
              {fmt.dateTime(p.created_at)}
            </p>
          </div>
          <KindChip post={p} />
        </header>
        <p className="text-lg whitespace-pre-line" lang={p.language} dir="auto">
          {p.text}
        </p>
        <TranslateBar text={p.text} />
        <PostPhotos post={p} large />
        <div className="text-muted-foreground flex flex-wrap items-center gap-3 text-sm">
          <span className="bg-surface-2 rounded-full px-2 py-0.5">
            {t(`feed.categories.${p.category}`, { defaultValue: p.category })}
          </span>
          {p.location?.place && (
            <span className="inline-flex items-center gap-1">
              <MapPin className="size-4" aria-hidden />
              {p.location.place}
            </span>
          )}
          {p.location?.lat != null && p.location?.lng != null && (
            <a
              className="text-primary underline-offset-2 hover:underline"
              href={`https://www.openstreetmap.org/?mlat=${p.location.lat}&mlon=${p.location.lng}#map=17/${p.location.lat}/${p.location.lng}`}
              target="_blank"
              rel="noreferrer"
            >
              {t('feed.open_map')}
            </a>
          )}
          {p.grievance_id && (
            <Link
              to={`/app/complaints/${p.grievance_id}`}
              className="text-primary underline-offset-2 hover:underline"
            >
              {t('feed.linked_complaint', { id: p.grievance_id })}
            </Link>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2 border-t pt-3">
          <LikeButton post={p} />
          {p.is_mine && (
            <>
              <span className="text-muted-foreground ms-auto text-sm">{t('feed.status_label')}</span>
              {STATUSES.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => status.mutate(s)}
                  disabled={status.isPending}
                  className={cn(
                    'min-h-9 rounded-full border px-3 text-sm',
                    p.status === s
                      ? 'bg-primary text-primary-foreground border-transparent'
                      : 'hover:bg-surface-2',
                  )}
                  data-testid={`status-${s}`}
                >
                  {t(`feed.status.${s}`)}
                </button>
              ))}
              <Button
                variant="ghost"
                size="icon"
                onClick={() => window.confirm(t('feed.delete_confirm')) && remove.mutate()}
                aria-label={t('feed.delete')}
              >
                <Trash2 className="size-4" aria-hidden />
              </Button>
            </>
          )}
        </div>
      </article>

      <section id="comments" className="space-y-3">
        <h2 className="font-display text-lg font-semibold">
          {t('feed.comments_count', { count: p.comments.length })}
        </h2>
        <form onSubmit={submit} className="flex items-end gap-2">
          <Textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={t('feed.comment_placeholder')}
            rows={2}
            maxLength={1000}
            aria-label={t('feed.comment_placeholder')}
            data-testid="comment-text"
          />
          <Button
            type="submit"
            size="icon"
            disabled={!text.trim() || comment.isPending}
            aria-label={t('feed.send')}
            data-testid="comment-send"
          >
            {comment.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <Send className="rtl-flip size-4" aria-hidden />
            )}
          </Button>
        </form>
        <ul className="space-y-2" data-testid="comment-list">
          {p.comments.map((c) => (
            <li key={c.id} className="bg-surface flex gap-3 rounded-[var(--radius-lg)] border p-3">
              <span
                className="bg-surface-2 grid size-8 shrink-0 place-items-center rounded-full text-xs font-semibold"
                aria-hidden
              >
                {initials(c.author.name)}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm">
                  <span className="font-semibold">{c.author.name}</span>{' '}
                  <span className="text-muted-foreground text-xs">{fmt.relative(c.created_at)}</span>
                </p>
                <p className="text-sm whitespace-pre-line" dir="auto">
                  {c.text}
                </p>
                <TranslateBar text={c.text} />
              </div>
              {c.is_mine && (
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => removeComment.mutate(c.id)}
                  aria-label={t('feed.delete_comment')}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </PageTransition>
  );
}
