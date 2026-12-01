// Brand. The product name is a placeholder: change it here and in services/api/app/core/config.py (APP_NAME),
// index.html and vite.config.ts (PWA manifest).
import type { DeepLang } from '@contracts/types';

export const BRAND = {
  name: 'CivicPulse',
  nativeName: { en: 'CivicPulse', hi: 'सिविकपल्स', te: 'సివిక్‌పల్స్', ur: 'سِوِک پلس' } satisfies Record<
    DeepLang,
    string
  >,
  tagline: {
    en: 'Your neighbourhood, together.',
    hi: 'आपका मोहल्ला, साथ मिलकर।',
    te: 'మన బస్తీ, అందరం కలిసి.',
    ur: 'آپ کا محلہ، مل جل کر۔',
  } satisfies Record<DeepLang, string>,
} as const;
