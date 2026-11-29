import type { DeepLang, DepartmentId, Role } from '@contracts/types';

export interface Profile {
  id: string;
  username?: string | null;
  role: Role;
  name: string;
  email?: string | null;
  preferred_language: DeepLang;
  department_id?: DepartmentId | null;
  designation?: string | null;
  office_name?: string | null;
  home?: { lat: number; lng: number; label?: string | null } | null;
  created_at?: string | null;
}

export type AuthStatus = 'loading' | 'authenticated' | 'anonymous';

export interface SignUpInput {
  username: string;
  password: string;
  name: string;
  preferred_language?: DeepLang;
}

export interface AuthContextValue {
  profile: Profile | null;
  status: AuthStatus;
  signIn: (username: string, password: string) => Promise<Profile>;
  signUp: (input: SignUpInput) => Promise<Profile>;
  signOut: () => Promise<void>;
  /** Re-read the signed-in profile (after editing it). */
  refresh: () => Promise<void>;
}

export const GOV_ROLES: Role[] = ['officer', 'supervisor', 'admin'];
export const CITIZEN_ROLES: Role[] = ['citizen'];

/** Where each role lands after login. */
export function homeForRole(role: Role | undefined | null): string {
  switch (role) {
    case 'officer':
    case 'supervisor':
      return '/officer';
    case 'admin':
      return '/admin';
    default:
      return '/app';
  }
}
