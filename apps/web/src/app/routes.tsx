// Central router. Lazy-imports each portal's routes.tsx:
//   /             → /app (citizen) or the role's home
//   /officer/*    → portals/officer/routes.tsx  (default export)
//   /supervisor/* → portals/officer/routes.tsx  (named export SupervisorRoutes)
//   /admin/*      → portals/admin/routes.tsx
//   everything else → portals/citizen/routes.tsx (/login /signup /app/* /track /guide /print/* and its own 404)
import { lazy, Suspense, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router';
import { RouteFallback } from '@/design/components/Skeletons';
import { useAuth } from '@/lib/auth/useAuth';
import { homeForRole } from '@/lib/auth/types';
import { ErrorBoundary } from './ErrorBoundary';

const CitizenRoutes = lazy(() => import('@/portals/citizen/routes'));
const OfficerRoutes = lazy(() => import('@/portals/officer/routes'));
const SupervisorRoutes = lazy(() =>
  import('@/portals/officer/routes').then((m) => ({ default: m.SupervisorRoutes })),
);
const AdminRoutes = lazy(() => import('@/portals/admin/routes'));

function Portal({ children }: { children: ReactNode }) {
  return (
    <ErrorBoundary>
      <Suspense fallback={<RouteFallback />}>{children}</Suspense>
    </ErrorBoundary>
  );
}

function Home() {
  const { status, profile } = useAuth();
  if (status === 'loading') return <RouteFallback />;
  return <Navigate to={status === 'authenticated' ? homeForRole(profile?.role) : '/login'} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route index element={<Home />} />
      <Route
        path="officer/*"
        element={
          <Portal>
            <OfficerRoutes />
          </Portal>
        }
      />
      <Route
        path="supervisor/*"
        element={
          <Portal>
            <SupervisorRoutes />
          </Portal>
        }
      />
      <Route
        path="admin/*"
        element={
          <Portal>
            <AdminRoutes />
          </Portal>
        }
      />
      <Route
        path="*"
        element={
          <Portal>
            <CitizenRoutes />
          </Portal>
        }
      />
    </Routes>
  );
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
