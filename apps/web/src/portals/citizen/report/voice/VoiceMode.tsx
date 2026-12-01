// Voice mode: an inline Voice Orb panel above the text box (the chat stays visible), voice-to-voice loop.
// listen → (silence 1.5 s or tap) → /chat/turn with input_mode 'voice' → speak the reply in its language → listen again.
// At `confirming`, yes/no words confirm or edit. Emergency, duplicates and submitted hand over to the normal UI.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Keyboard, Mic, VolumeX, X } from 'lucide-react';
import type { DeepLang, Lang } from '@contracts/types';
import { Button } from '@/design/ui/button';
import { LANGUAGE_NAMES } from '@/lib/i18n';
import { usePrefs } from '@/lib/prefs/store';
import { cancelSpeech, speakText } from '@/lib/tts/useSpeak';
import type { ChatSession } from '../useChatSession';
import { Orb, type OrbState } from './Orb';
import { useVoiceInput, type VoiceLang } from './useVoiceInput';
import { VoiceLangChip } from './VoiceLangChip';
import { matchConfirmWord } from './voiceWords';
import { useBackToClose } from '../../components/useBackToClose';
import { DEMO_KUKATPALLY, DEMO_PHRASES } from '../../demo/demoKit';
import { useNavigate } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { api, qk } from '@/lib/api/endpoints';
import { toast } from 'sonner';
import { matchNavCommand, NAV_PATHS } from './navCommands';

type Phase = 'consent' | 'ready' | 'listening' | 'thinking' | 'speaking' | 'denied' | 'unsupported';

const HANDOVER = new Set(['emergency', 'duplicate_check', 'submitted']);
const TIP_KEY = 'jv.voice.noTtsTip';

export function VoiceMode({
  chat,
  uiLang,
  onClose,
  onEdit,
}: {
  chat: ChatSession;
  uiLang: DeepLang;
  onClose: () => void;
  onEdit: () => void;
}) {
  const { t } = useTranslation('citizen');
  const navigate = useNavigate();
  const prefs = usePrefs();
  // Auto-detect by default (Whisper decides English / Hindi / Hinglish per turn). On a server without Whisper
  // (the free live demo) the browser's own recognizer needs a language, so it starts in the app language there.
  const deployment = useQuery({ queryKey: qk.deployment, queryFn: ({ signal }) => api.deployment(signal), staleTime: Infinity, retry: false });
  const serverSpeech = deployment.data ? !deployment.data.limits.includes('speech') : true;
  const [picked, setPicked] = useState<VoiceLang | null>(null);
  const vlang: VoiceLang = picked ?? (serverSpeech ? 'auto' : uiLang);
  const setVlang = setPicked;
  const [phase, setPhase] = useState<Phase>(prefs.consent_microphone === true ? 'ready' : 'consent');
  const [noVoice, setNoVoice] = useState<string | null>(null);
  const [tipShown] = useState(() => {
    try {
      return localStorage.getItem(TIP_KEY) === '1';
    } catch {
      return false;
    }
  });
  // The reply already on screen when voice mode opens is not re-spoken.
  const lastSpoken = useRef<unknown>(chat.response);
  const looping = useRef(true);

  const stage = chat.stage;
  const res = chat.response;

  const onFinal = useCallback(
    (text: string) => {
      setPhase('thinking');
      if (chat.stage === 'confirming') {
        const word = matchConfirmWord(text);
        if (word === 'yes') {
          chat.send({
            action: 'confirm',
            display: text,
            input_mode: 'voice',
            submit_options: { is_anonymous: usePrefs.getState().anonymous_default, is_private: false },
          });
          return;
        }
        if (word === 'no') {
          onEdit();
          return;
        }
      }
      // S10: "open my complaints" / "నా ఫిర్యాదులు" etc. navigate instead of becoming a complaint.
      const nav = matchNavCommand(text);
      if (nav) {
        toast(t('voice.nav_opening', { page: t(`nav.${nav}`, { ns: 'common' }) }));
        onClose();
        navigate(NAV_PATHS[nav]);
        return;
      }
      chat.send({ text, input_mode: 'voice' });
    },
    [chat, onEdit, onClose, navigate, t],
  );

  const input = useVoiceInput({ lang: vlang, onFinal });
  useBackToClose('voice', onClose);
  // Stable callbacks (the hook returns a new object every render).
  const { start: startInput, stop: stopInput, cancel: cancelInput } = input;

  // Microphone failures.
  useEffect(() => {
    if (input.status === 'denied') setPhase('denied');
    else if (input.status === 'unsupported') setPhase('unsupported');
    else if (input.status === 'listening') setPhase('listening');
    else if (input.status === 'transcribing') setPhase('thinking');
    else if (input.status === 'error') setPhase('ready');
    // P6: a turn that produced nothing (no speech, empty recording) must not leave the UI stuck on
    // "Listening…": show "tap to speak" again. A delivered transcript moves on to "thinking" right after.
    else if (input.status === 'idle') setPhase((p) => (p === 'listening' ? 'ready' : p));
  }, [input.status]);

  const listen = useCallback(() => {
    cancelSpeech();
    looping.current = true;
    startInput();
  }, [startInput]);

  // When a new reply arrives: speak it in its language, then listen again (or hand over).
  useEffect(() => {
    if (!res || chat.pending || lastSpoken.current === res) return;
    lastSpoken.current = res;
    if (HANDOVER.has(res.stage)) {
      onClose();
      return;
    }
    let alive = true;
    setPhase('speaking');
    (async () => {
      const lang = res.reply.lang as Lang;
      const result = await speakText(res.reply.original, lang);
      if (result === 'unavailable') setNoVoice(LANGUAGE_NAMES[lang]?.native ?? lang);
      if (res.stage === 'confirming' && alive && result !== 'cancelled')
        await speakText(t('voice.say_yes'), uiLang);
      if (!alive) return;
      if (looping.current) listen();
      else setPhase('ready');
    })();
    return () => {
      alive = false;
    };
  }, [res, chat.pending, onClose, listen, t, uiLang]);

  useEffect(() => {
    if (chat.pending) setPhase('thinking');
  }, [chat.pending]);

  // Close on Escape; stop speech when leaving.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      cancelSpeech();
    };
  }, [onClose]);

  const tapOrb = () => {
    if (phase === 'listening') stopInput();
    else if (phase === 'speaking') {
      cancelSpeech();
      listen();
    } else if (phase === 'ready') listen();
  };

  const orbState: OrbState =
    phase === 'listening'
      ? 'listening'
      : phase === 'thinking'
        ? 'thinking'
        : phase === 'speaking'
          ? 'speaking'
          : 'idle';
  const lastUser = [...chat.snap.messages].reverse().find((m) => m.role === 'user');
  const caption = input.caption || lastUser?.text;

  // Compact panel that sits right above the (disabled) text box: small orb, status, what was heard.
  // Bot replies appear in the normal chat above, and the confirmation card is the usual one.
  return (
    <section
      aria-label={t('voice.title')}
      className="relative px-1 pt-1 pb-2"
      data-testid="voice-mode"
    >
      <div className="flex items-center justify-between gap-2">
        <VoiceLangChip
          value={vlang}
          onChange={(v) => {
            cancelInput();
            setVlang(v);
            setPhase('ready');
          }}
          disabled={phase === 'thinking'}
        />
        <Button
          variant="ghost"
          size="sm"
          className="text-muted-foreground hover:text-text h-9 rounded-full"
          onClick={onClose}
          aria-label={t('voice.close')}
          data-testid="voice-close"
        >
          <X className="size-5" aria-hidden />
          <span>{t('voice.type_instead')}</span>
        </Button>
      </div>

      {phase === 'consent' ? (
        <div className="mx-auto max-w-sm space-y-3 py-2 text-center" data-testid="mic-preprompt">
          <Mic className="text-primary mx-auto size-7" aria-hidden />
          <p className="font-semibold">{t('voice.consent_title')}</p>
          <p className="text-muted-foreground text-xs leading-relaxed">{t('voice.consent_body')}</p>
          <Button
            className="h-11 w-full"
            onClick={() => {
              prefs.set({ consent_microphone: true });
              listen();
            }}
            data-testid="mic-allow"
          >
            {t('voice.consent_allow')}
          </Button>
        </div>
      ) : phase === 'denied' || phase === 'unsupported' ? (
        <div className="mx-auto max-w-sm space-y-2 py-2 text-center" role="alert" data-testid="mic-denied">
          <p className="font-semibold">{phase === 'denied' ? t('voice.denied_title') : t('voice.unsupported_title')}</p>
          <p className="text-muted-foreground text-xs">{phase === 'denied' ? t('voice.denied_body') : t('voice.unsupported_body')}</p>
          <Button className="h-10" onClick={onClose}>
            <Keyboard className="size-4" aria-hidden />
            {t('voice.type_instead')}
          </Button>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-1.5">
          <button
            type="button"
            onClick={tapOrb}
            disabled={phase === 'thinking'}
            className="relative size-28 rounded-full outline-offset-4 focus-visible:outline-primary focus-visible:outline-2"
            aria-label={
              phase === 'listening' ? t('voice.tap_stop') : phase === 'speaking' ? t('voice.tap_skip') : t('voice.tap_speak')
            }
            data-testid="voice-orb-button"
          >
            <Orb levelRef={input.levelRef} state={orbState} className="size-full" />
          </button>
          <p
            className="text-muted-foreground text-xs font-medium tracking-wide uppercase"
            aria-live="polite"
            data-testid="voice-status"
            data-phase={phase}
          >
            {t(`voice.status.${phase}`)}
          </p>
          {caption && (
            <p className="line-clamp-2 max-w-md text-center text-sm" dir="auto" data-testid="voice-caption">
              “{caption}”
            </p>
          )}
          {!chat.response && (phase === 'ready' || phase === 'listening') && !caption && (
            <p className="text-muted-foreground max-w-xs text-center text-[11px]">{t('voice.nav_hint')}</p>
          )}
          {/* Example phrase: lets people try the voice flow without a microphone. */}
          {!chat.response && phase !== 'thinking' && (
            <button
              type="button"
              className="jv-press text-muted-foreground hover:text-text min-h-8 rounded-full border border-dashed px-3 text-xs font-medium"
              onClick={() => {
                cancelInput();
                chat.setLocation(DEMO_KUKATPALLY);
                onFinal(DEMO_PHRASES.live_wire.text);
              }}
              data-testid="demo-voice-phrase"
            >
              {t('demo.voice_phrase')}
            </button>
          )}
          {stage === 'confirming' && (
            <p className="text-muted-foreground text-center text-xs" data-testid="voice-confirm">
              {t('voice.say_yes')}
            </p>
          )}
          {noVoice && !tipShown && (
            <p
              className="bg-warning/12 flex w-full items-start gap-2 rounded-xl p-2 text-xs"
              role="status"
              data-testid="no-voice-tip"
            >
              <VolumeX className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>
                {t('voice.no_voice', { lang: noVoice })}{' '}
                <button
                  type="button"
                  className="underline"
                  onClick={() => {
                    try {
                      localStorage.setItem(TIP_KEY, '1');
                    } catch {
                      /* ignore */
                    }
                    setNoVoice(null);
                  }}
                >
                  {t('voice.got_it')}
                </button>
              </span>
            </p>
          )}
        </div>
      )}
    </section>
  );
}
