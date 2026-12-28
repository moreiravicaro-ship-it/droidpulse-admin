'use client';

import { Loader2 } from 'lucide-react';
import { Dashboard } from '@/components/dashboard';
import { LoginForm } from '@/components/auth/login-form';
import { useAuth } from '@/lib/auth';

export default function HomePage() {
  const { isAuthenticated, isLoading, login } = useAuth();

  if (isLoading && !isAuthenticated) {
    return (
      <main className="dp-shell flex items-center justify-center px-4" aria-busy="true">
        <div role="status" aria-live="polite" className="flex flex-col items-center gap-3 text-center">
          <Loader2 aria-hidden="true" className="h-10 w-10 animate-spin text-primary-400" />
          <p className="text-sm text-dark-300">Carregando o painel da farm…</p>
        </div>
      </main>
    );
  }

  if (!isAuthenticated) {
    return <LoginForm onLogin={login} />;
  }

  return <Dashboard />;
}
