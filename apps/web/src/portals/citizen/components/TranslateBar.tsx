// "Translate" under any user-written text (posts, comments, complaints, officer messages): English, हिन्दी,
// Hinglish (Hindi in English letters), తెలుగు or اردو. The translation shows under the original, labelled as machine translation,
// with "Show original". Runs on our server (NLLB-200 + Hinglish rules); POST /translate.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useMutation } from '@tanstack/react-query';
import { Languages, Loader2, X } from 'lucide-react';
import { toast } from 'sonner';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/design/ui/dropdown-menu';
import { errorMessage } from '@/lib/api/client';
import { api, type TranslateLang, type TranslateResponse } from '@/lib/api/endpoints';
import { cn } from '@/lib/utils';

const SCRIPT: Partial<Record<TranslateLang, RegExp>> = { hi: /[ऀ-ॿ]/, te: /[ఀ-౿]/, ur: /[؀-ۿ]/ };
const TARGETS: TranslateLang[] = ['en', 'hi', 'hinglish', 'te', 'ur'];

export function TranslateBar({ text, className }: { text: string; className?: string }) {
  const { t } = useTranslation('common');
  const [result, setResult] = useState<TranslateResponse | null>(null);
  const m = useMutation({
    mutationFn: (to: TranslateLang) => api.translate({ text, to }),
    onSuccess: (r) => setResult(r),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!text?.trim()) return null;
  // Text already in a script is not offered that same language (Hinglish → Hindi script works, so it stays).
  const options = TARGETS.filter((l) => !SCRIPT[l]?.test(text));

  return (
    <div className={cn('space-y-1.5', className)} data-testid="translate-bar">
      <DropdownMenu>
        <DropdownMenuTrigger
          className="text-muted-foreground hover:text-text inline-flex min-h-8 items-center gap-1 rounded-full text-xs font-medium"
          disabled={m.isPending}
          data-testid="translate-button"
        >
          {m.isPending ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
          ) : (
            <Languages className="size-3.5" aria-hidden />
          )}
          {m.isPending ? t('translate.working') : t('translate.button')}
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          {options.map((l) => (
            <DropdownMenuItem key={l} onSelect={() => m.mutate(l)} data-testid={`translate-to-${l}`}>
              {t(`translate.to_${l}`)}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      {result && (
        <div
          className="bg-surface-2 rounded-[var(--radius-lg)] border-s-2 border-s-[var(--accent)] px-3 py-2"
          data-testid="translation"
        >
          <p
            className="text-sm whitespace-pre-line"
            lang={result.to === 'hinglish' ? 'en' : result.to}
            dir={result.to === 'ur' ? 'rtl' : 'ltr'}
          >
            {result.text}
          </p>
          <p className="text-muted-foreground mt-1 flex flex-wrap items-center gap-x-2 text-[11px]">
            <span>{t('translate.label', { lang: t(`translate.to_${result.to}`) })}</span>
            <button
              type="button"
              onClick={() => setResult(null)}
              className="hover:text-text inline-flex items-center gap-0.5 underline-offset-2 hover:underline"
            >
              <X className="size-3" aria-hidden />
              {t('translate.show_original')}
            </button>
          </p>
        </div>
      )}
    </div>
  );
}
