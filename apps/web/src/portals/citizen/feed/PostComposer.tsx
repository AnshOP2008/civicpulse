// "Share with your community": flag a problem, share one you solved, or post an update. Photos (up to 4),
// category, and an optional place (typed name and/or current GPS position).
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CircleCheckBig, Flag, Loader2, LocateFixed, Megaphone, X } from 'lucide-react';
import { toast } from 'sonner';
import type { Media, PostKind } from '@contracts/types';
import { Button } from '@/design/ui/button';
import { Input } from '@/design/ui/input';
import { Textarea } from '@/design/ui/textarea';
import { errorMessage, mediaUrl } from '@/lib/api/client';
import { api, qk } from '@/lib/api/endpoints';
import { cn } from '@/lib/utils';
import { PhotoButton, usePhotoUpload } from '../report/PhotoAttach';

const KINDS: { kind: PostKind; icon: typeof Flag }[] = [
  { kind: 'flagged', icon: Flag },
  { kind: 'solved', icon: CircleCheckBig },
  { kind: 'update', icon: Megaphone },
];

export function PostComposer({ onPosted, initialOpen = false }: { onPosted?: () => void; initialOpen?: boolean }) {
  const { t } = useTranslation('citizen');
  const qc = useQueryClient();
  const meta = useQuery({ queryKey: qk.feed.meta, queryFn: ({ signal }) => api.feedMeta(signal), staleTime: Infinity });
  const [open, setOpen] = useState(initialOpen);
  const [kind, setKind] = useState<PostKind>('flagged');
  const [text, setText] = useState('');
  const [category, setCategory] = useState('other');
  const [place, setPlace] = useState('');
  const [gps, setGps] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [media, setMedia] = useState<Media[]>([]);
  const max = meta.data?.max_photos ?? 4;
  const photo = usePhotoUpload((m) => setMedia((x) => [...x, m].slice(0, max)), gps ?? undefined, 'post');

  const reset = () => {
    setText('');
    setPlace('');
    setGps(null);
    setMedia([]);
    setCategory('other');
    setKind('flagged');
    setOpen(false);
  };
  const create = useMutation({
    mutationFn: () =>
      api.createPost({
        kind,
        text: text.trim(),
        category,
        media_ids: media.map((m) => m.id),
        location: gps || place.trim() ? { ...(gps ?? {}), place: place.trim() || undefined } : undefined,
      }),
    onSuccess: () => {
      toast.success(t('feed.posted'));
      qc.invalidateQueries({ queryKey: qk.feed.all });
      qc.invalidateQueries({ queryKey: qk.progress });
      reset();
      onPosted?.();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const locate = () => {
    if (!navigator.geolocation) return toast.error(t('feed.no_gps'));
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setGps({ lat: p.coords.latitude, lng: p.coords.longitude });
        setLocating(false);
      },
      () => {
        toast.error(t('feed.no_gps'));
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (text.trim().length < 3) return toast.error(t('feed.too_short'));
    create.mutate();
  };

  if (!open)
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="bg-surface text-muted-foreground hover:border-primary/50 flex w-full items-center gap-3 rounded-[var(--radius-xl)] border p-4 text-start"
        data-testid="composer-open"
      >
        <Megaphone className="text-primary size-5" aria-hidden />
        {t('feed.composer_prompt')}
      </button>
    );

  return (
    <form onSubmit={submit} className="bg-surface space-y-3 rounded-[var(--radius-xl)] border p-4" data-testid="composer">
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t('feed.kind_label')}>
        {KINDS.map(({ kind: k, icon: Icon }) => (
          <button
            key={k}
            type="button"
            role="radio"
            aria-checked={kind === k}
            onClick={() => setKind(k)}
            className={cn(
              'inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 text-sm font-medium',
              kind === k ? 'bg-primary text-primary-foreground border-transparent' : 'hover:bg-surface-2',
            )}
          >
            <Icon className="size-4" aria-hidden />
            {t(`feed.compose_kind.${k}`)}
          </button>
        ))}
      </div>
      <Textarea
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={t(`feed.placeholder.${kind}`)}
        maxLength={2000}
        rows={4}
        aria-label={t('feed.text_label')}
        data-testid="composer-text"
      />
      {media.length > 0 && (
        <ul className="flex gap-2 overflow-x-auto">
          {media.map((m) => (
            <li key={m.id} className="relative shrink-0">
              <img src={mediaUrl(m.url)} alt="" className="size-20 rounded-xl object-cover" />
              <button
                type="button"
                className="bg-text/70 absolute end-1 top-1 grid size-6 place-items-center rounded-full text-white"
                onClick={() => setMedia((x) => x.filter((y) => y.id !== m.id))}
                aria-label={t('feed.remove_photo')}
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          <span className="text-muted-foreground">{t('feed.category')}</span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="bg-bg h-10 w-full rounded-md border px-3"
            data-testid="composer-category"
          >
            {(meta.data?.categories ?? ['other']).map((c) => (
              <option key={c} value={c}>
                {t(`feed.categories.${c}`, { defaultValue: c })}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-muted-foreground">{t('feed.place')}</span>
          <div className="flex gap-2">
            <Input value={place} onChange={(e) => setPlace(e.target.value)} placeholder={t('feed.place_hint')} maxLength={160} />
            <Button
              type="button"
              variant={gps ? 'default' : 'outline'}
              size="icon"
              onClick={locate}
              disabled={locating}
              aria-label={t('feed.use_gps')}
              title={gps ? t('feed.gps_added') : t('feed.use_gps')}
            >
              {locating ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <LocateFixed className="size-4" aria-hidden />}
            </Button>
          </div>
        </label>
      </div>
      {photo.inputEl}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          {media.length < max && <PhotoButton onClick={photo.open} busy={photo.busy} />}
          <span className="text-muted-foreground text-xs">{t('feed.photos_count', { count: media.length, max })}</span>
        </div>
        <div className="flex gap-2">
          <Button type="button" variant="ghost" onClick={reset}>
            {t('feed.cancel')}
          </Button>
          <Button type="submit" disabled={create.isPending || photo.busy} data-testid="composer-submit">
            {create.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}
            {t('feed.post_cta')}
          </Button>
        </div>
      </div>
    </form>
  );
}
