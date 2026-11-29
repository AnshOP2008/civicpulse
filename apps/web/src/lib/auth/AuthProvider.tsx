// AuthProvider: username/password accounts; the server keeps the session in an httpOnly cookie.
import { createContext, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { request } from '@/lib/api/client';
import type { AuthContextValue, AuthStatus, Profile, SignUpInput } from './types';

export const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [status, setStatus] = useState<AuthStatus>('loading');

  const apply = useCallback((p: Profile | null) => {
    setProfile(p);
    setStatus(p ? 'authenticated' : 'anonymous');
  }, []);

  const refresh = useCallback(async () => {
    try {
      apply(await request<Profile>('GET', '/me'));
    } catch {
      apply(null); // 401 = signed out; a network error also leaves the app on the sign-in screen
    }
  }, [apply]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const afterChange = useCallback(() => {
    // Everything user-scoped must refetch for the new identity.
    qc.removeQueries({ queryKey: ['jv'] });
  }, [qc]);

  const value = useMemo<AuthContextValue>(
    () => ({
      profile,
      status,
      refresh,
      signIn: async (username, password) => {
        const res = await request<{ profile: Profile }>('POST', '/auth/login', { body: { username, password } });
        afterChange();
        apply(res.profile);
        return res.profile;
      },
      signUp: async (input: SignUpInput) => {
        const res = await request<{ profile: Profile }>('POST', '/auth/signup', { body: input });
        afterChange();
        apply(res.profile);
        return res.profile;
      },
      signOut: async () => {
        try {
          await request('POST', '/auth/logout', { body: {} });
        } finally {
          afterChange();
          apply(null);
        }
      },
    }),
    [profile, status, refresh, afterChange, apply],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
