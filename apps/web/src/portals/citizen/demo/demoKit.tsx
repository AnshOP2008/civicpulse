// Example complaints: sample phrases (and their places) that pre-fill the composer, so anyone can try the flow
// quickly. Nothing is sent automatically: the person still presses Send / Confirm.
import { useTranslation } from 'react-i18next';
import { Clapperboard } from 'lucide-react';
import type { Location } from '@contracts/types';
import { cn } from '@/lib/utils';

export const DEMO_PHRASES = {
  live_wire: {
    lang: 'hi',
    text: 'हमारे स्कूल के पास बिजली का तार टूटकर सड़क पर गिर गया है, बच्चे वहीं से जाते हैं, Kukatpally',
  },
  pothole: { lang: 'en', text: 'Miyapur X roads par bada gaddha hai, bikes gir rahi hain' },
  water: { lang: 'hi', text: 'हमारे मोहल्ले में नलों में गंदा पानी आ रहा है, Charminar' },
} as const;
export type DemoPhraseKey = keyof typeof DEMO_PHRASES;

/** Miyapur X Roads, next to the seeded pothole cluster (so the duplicate check finds it). */
export const DEMO_MIYAPUR: Location = {
  lat: 17.498,
  lng: 78.3622,
  address: 'Miyapur X Roads',
  landmark: 'Miyapur X Roads',
  source: 'pin',
  accuracy_m: 10,
};

/** Kukatpally school lane (live-wire example). */
export const DEMO_KUKATPALLY: Location = {
  lat: 17.4849,
  lng: 78.4138,
  address: 'Near ZPHS School, Kukatpally',
  landmark: 'ZPHS School',
  source: 'pin',
  accuracy_m: 10,
};

export const DEMO_STREETLIGHT_CASES = ['GRV-2026-000645', 'GRV-2026-000119'] as const;

/** The synthetic pothole photo bundled in /public/demo (generated, no real imagery). */
export async function loadDemoPhoto(): Promise<File> {
  const res = await fetch('/demo/pothole-miyapur.jpg');
  const blob = await res.blob();
  return new File([blob], 'pothole-miyapur.jpg', { type: 'image/jpeg' });
}

export const demoEnabled = () => true;

/** Small dashed "try an example" chips. */
export function DemoChips({
  keys,
  onPick,
  className,
}: {
  keys: DemoPhraseKey[];
  onPick: (key: DemoPhraseKey) => void;
  className?: string;
}) {
  const { t } = useTranslation('citizen');
  return (
    <div
      className={cn('flex flex-wrap items-center gap-2', className)}
      role="group"
      aria-label={t('demo.inputs')}
      data-testid="demo-chips"
    >
      <Clapperboard className="text-muted-foreground size-4" aria-hidden />
      {keys.map((k) => (
        <button
          key={k}
          type="button"
          onClick={() => onPick(k)}
          className="jv-press text-muted-foreground hover:text-text hover:border-primary/50 min-h-9 rounded-full border border-dashed px-3 text-xs font-medium"
          data-testid={`demo-${k}`}
        >
          {t(`demo.${k}`)}
        </button>
      ))}
    </div>
  );
}
