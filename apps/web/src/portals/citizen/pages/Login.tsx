// Sign in / create account. Anyone can create a citizen account; officers and admins sign in with seeded accounts.
// Role-based redirect after sign-in (citizen → /app, officer/supervisor → /officer, admin → /admin).
import { useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { CloudSun, Loader2, Megaphone, Mic } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/design/ui/button';
import { Input } from '@/design/ui/input';
import { Label } from '@/design/ui/label';
import { PageTransition } from '@/design/components';
import { BRAND } from '@/app/brand';
import { errorMessage } from '@/lib/api/client';
import { useAuth } from '@/lib/auth/useAuth';
import { homeForRole, type Profile } from '@/lib/auth/types';
import { usePrefs } from '@/lib/prefs/store';

// Demo city accounts (password = username). Full list: DEMO_ACCOUNTS.md in the repository.
const DEMO_ACCOUNTS: [string, 'citizen' | 'officer' | 'supervisor' | 'admin'][] = [
  ['lakshmi', 'citizen'],
  ['bob', 'citizen'],
  ['sunitha.lights', 'officer'],
  ['supervisor', 'supervisor'],
  ['admin', 'admin'],
];

export default function Login() {
  const { t, i18n } = useTranslation('citizen');
  const auth = useAuth();
  const onboarded = usePrefs((s) => s.onboarded);
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const signup = location.pathname.startsWith('/signup');
  const [busy, setBusy] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');

  const done = (p: Profile) => {
    const next = params.get('next');
    const target = next && next.startsWith('/') ? next : homeForRole(p.role);
    const citizen = p.role === 'citizen';
    navigate(citizen && !onboarded ? `/onboarding?next=${encodeURIComponent(target)}` : target, { replace: true });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const lang = i18n.language === 'hi' ? 'hi' : 'en';
      done(
        signup
          ? await auth.signUp({ username, password, name: name || username, preferred_language: lang })
          : await auth.signIn(username, password),
      );
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const keep = params.toString() ? `?${params.toString()}` : '';
  const points = [
    { icon: Megaphone, text: t('login.point_feed') },
    { icon: Mic, text: t('login.point_report') },
    { icon: CloudSun, text: t('login.point_climate') },
  ];

  return (
    <PageTransition className="mx-auto max-w-4xl">
      <div className="bg-surface overflow-hidden rounded-[var(--radius-xl)] border md:grid md:grid-cols-[1fr_1.1fr]">
        <div
          className="relative hidden flex-col justify-between gap-8 p-8 text-white md:flex"
          style={{
            background:
              'radial-gradient(70% 60% at 80% 20%, color-mix(in oklab, #FF7A1A 45%, transparent), transparent 70%), radial-gradient(60% 50% at 10% 90%, color-mix(in oklab, #22D3C5 35%, transparent), transparent 70%), #070A12',
          }}
        >
          <p className="font-mono text-xs tracking-[0.2em] text-white/70 uppercase">{BRAND.name}</p>
          <div className="space-y-4">
            <h1 className="font-display text-3xl leading-tight font-semibold">{t('login.hero')}</h1>
            <ul className="space-y-3 text-sm text-white/85">
              {points.map(({ icon: Icon, text }) => (
                <li key={text} className="flex items-start gap-3">
                  <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
                  {text}
                </li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-white/60">{t('login.footer')}</p>
        </div>

        <form className="space-y-5 p-6 md:p-8" onSubmit={submit}>
          <div className="space-y-1">
            <h2 className="font-display text-2xl font-semibold">
              {signup ? t('login.create_title') : t('login.sign_in_title')}
            </h2>
            <p className="text-muted-foreground text-sm">
              {signup ? t('login.create_sub') : t('login.sign_in_sub')}
            </p>
          </div>
          {signup && (
            <div className="space-y-2">
              <Label htmlFor="name">{t('login.name')}</Label>
              <Input id="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="username">{t('login.username')}</Label>
            <Input
              id="username"
              autoComplete="username"
              autoCapitalize="none"
              required
              minLength={3}
              value={username}
              onChange={(e) => setUsername(e.target.value.toLowerCase())}
            />
            {signup && <p className="text-muted-foreground text-xs">{t('login.username_hint')}</p>}
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">{t('login.password')}</Label>
            <Input
              id="password"
              type="password"
              autoComplete={signup ? 'new-password' : 'current-password'}
              required
              minLength={1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <Button type="submit" className="h-12 w-full rounded-full text-base" disabled={busy}>
            {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
            {signup ? t('login.create_cta') : t('login.sign_in_cta')}
          </Button>
          {!signup && (
            <div className="bg-surface-2 space-y-2 rounded-[var(--radius-lg)] p-3" data-testid="demo-accounts">
              <p className="text-muted-foreground text-xs">{t('login.demo_hint')}</p>
              <div className="flex flex-wrap gap-2">
                {DEMO_ACCOUNTS.map(([u, role]) => (
                  <button
                    key={u}
                    type="button"
                    className="border-border bg-surface hover:border-primary rounded-full border px-3 py-1 text-xs"
                    onClick={() => {
                      setUsername(u);
                      setPassword(u);
                    }}
                  >
                    <span className="font-medium">{u}</span> · {t(`login.demo_role_${role}`)}
                  </button>
                ))}
              </div>
            </div>
          )}
          <p className="text-muted-foreground text-center text-sm">
            {signup ? t('login.have_account') : t('login.no_account')}{' '}
            <Link className="text-primary font-medium underline-offset-4 hover:underline" to={`${signup ? '/login' : '/signup'}${keep}`}>
              {signup ? t('login.sign_in_link') : t('login.create_link')}
            </Link>
          </p>
        </form>
      </div>
    </PageTransition>
  );
}
