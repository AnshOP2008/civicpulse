// App-wide providers: QueryClient, prefs → <html>, i18n, Auth, live events, toasts, tooltips.
import { Suspense, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'motion/react';
import { I18nextProvider } from 'react-i18next';
import { TooltipProvider } from '@/design/ui/tooltip';
import { RouteFallback } from '@/design/components/Skeletons';
import { ApiRequestError } from '@/lib/api/client';
import { AuthProvider } from '@/lib/auth/AuthProvider';
import { i18n } from '@/lib/i18n';
import { useLiveEvents } from '@/lib/live/useLiveEvents';
import { IdleImport } from './AfterIdle';
import { usePrefsToDocument, useReducedMotion, useTheme } from '@/lib/prefs/store';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Don't retry auth/validation errors; retry network/5xx once.
      retry: (count, error) => !(error instanceof ApiRequestError && error.status < 500) && count < 1,
    },
    mutations: { retry: false },
  },
});

function PrefsSync() {
  usePrefsToDocument();
  return null;
}

function LiveEventsMount() {
  useLiveEvents();
  return null;
}

// P6: sonner loads after idle (off the critical path). Toasts are only raised by user actions and live events.
const loadToaster = () => import('sonner').then((m) => m.Toaster);

function ThemedToaster() {
  const theme = useTheme();
  return (
    <IdleImport
      loader={loadToaster}
      timeout={1500}
      props={{ theme: theme === 'ink' ? 'dark' : 'light', position: 'top-center', richColors: true, closeButton: true }}
    />
  );
}

/** P7: one switch for every motion component — reduced motion (OS or in-app toggle) drops transforms, keeps fades. */
function MotionPrefs({ children }: { children: ReactNode }) {
  const reduced = useReducedMotion();
  return <MotionConfig reducedMotion={reduced ? 'always' : 'never'}>{children}</MotionConfig>;
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <MotionPrefs>
      <QueryClientProvider client={queryClient}>
        <I18nextProvider i18n={i18n}>
          <PrefsSync />
          <TooltipProvider delayDuration={300}>
            <Suspense fallback={<RouteFallback />}>
              <AuthProvider>
                <LiveEventsMount />
                {children}
              </AuthProvider>
            </Suspense>
          </TooltipProvider>
          <ThemedToaster />
        </I18nextProvider>
      </QueryClientProvider>
    </MotionPrefs>
  );
}

