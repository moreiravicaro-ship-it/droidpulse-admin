'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Smartphone, Lock, Mail, AlertCircle, Loader2, Eye, EyeOff, Cpu, Gauge, Server } from 'lucide-react';
import { FARM_CAPACITY, FARM_HARDWARE } from '@/components/farm-status';

interface LoginFormProps {
  onLogin: (email: string, password: string, totpCode?: string) => Promise<void>;
}

export function LoginForm({ onLogin }: LoginFormProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsLoading(true);
    try {
      await onLogin(email.trim(), password, totpCode || undefined);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.response?.data?.error || 'Falha na autenticação. Verifique e-mail e senha.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <main className="dp-shell flex items-center justify-center px-4 py-10">
      <div className="grid w-full max-w-5xl items-stretch gap-6 lg:grid-cols-[1.1fr_1fr]">
        {/* Contexto da farm (some em telas pequenas para o formulário vir primeiro) */}
        <section aria-label="Sobre a farm" className="dp-card order-2 flex flex-col justify-between p-6 sm:p-8 lg:order-1">
          <div>
            <div className="inline-flex items-center justify-center rounded-2xl bg-primary-600/20 p-3">
              <Smartphone aria-hidden="true" className="h-8 w-8 text-primary-300" />
            </div>
            <h1 className="mt-5 text-3xl font-bold tracking-tight text-white">DroidPulse</h1>
            <p className="mt-2 max-w-md leading-relaxed text-dark-300">
              Farm Android em casa: aparelhos, licenças e tarefas em um só painel, com o status do provedor
              (simulado, VMOS ou redroid) sempre visível.
            </p>
          </div>

          <ul className="mt-8 space-y-4 text-sm">
            <li className="flex items-start gap-3">
              <Cpu aria-hidden="true" className="mt-0.5 h-5 w-5 flex-shrink-0 text-primary-300" />
              <span className="text-dark-300">
                <strong className="text-white">Hardware atual:</strong> {FARM_HARDWARE}
              </span>
            </li>
            <li className="flex items-start gap-3">
              <Gauge aria-hidden="true" className="mt-0.5 h-5 w-5 flex-shrink-0 text-cyan-300" />
              <span className="text-dark-300">
                <strong className="text-white">Capacidade estimada:</strong> {FARM_CAPACITY.tiktok} TikTok
                simultâneos ou até {FARM_CAPACITY.light} apps leves{' '}
                <span className="text-amber-300">(estimativa, não garantia)</span>.
              </span>
            </li>
            <li className="flex items-start gap-3">
              <Server aria-hidden="true" className="mt-0.5 h-5 w-5 flex-shrink-0 text-amber-300" />
              <span className="text-dark-300">
                Em modo <strong className="text-white">simulado</strong>, tarefas são registradas sem acionar
                nenhum Android real.
              </span>
            </li>
          </ul>
        </section>

        {/* Formulário */}
        <section aria-labelledby="admin-login-title" className="dp-card order-1 p-6 sm:p-8 lg:order-2">
          <h2 id="admin-login-title" className="text-2xl font-bold text-white">
            Acesso do administrador
          </h2>
          <p className="mt-1 text-sm text-dark-400">Entre para gerenciar a farm, licenças e aparelhos.</p>

          {error && (
            <div role="alert" className="dp-alert-error mt-6">
              <AlertCircle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>{error}</p>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-5" aria-busy={isLoading}>
            <div>
              <label htmlFor="admin-email" className="dp-label">
                E-mail <span aria-hidden="true" className="text-red-400">*</span>
              </label>
              <div className="relative">
                <Mail aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-dark-400" />
                <input
                  id="admin-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="seu@email.com"
                  className="dp-input pl-10"
                  disabled={isLoading}
                  autoComplete="email"
                  autoFocus
                />
              </div>
            </div>
            <div>
              <label htmlFor="admin-password" className="dp-label">
                Senha <span aria-hidden="true" className="text-red-400">*</span>
              </label>
              <div className="relative">
                <Lock aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-dark-400" />
                <input
                  id="admin-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Sua senha"
                  className="dp-input pl-10 pr-12"
                  disabled={isLoading}
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-dark-400 transition-colors hover:text-white"
                  aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff aria-hidden="true" className="h-5 w-5" /> : <Eye aria-hidden="true" className="h-5 w-5" />}
                </button>
              </div>
            </div>
            <div>
              <label htmlFor="admin-totp" className="dp-label">Código 2FA (se ativado)</label>
              <input id="admin-totp" className="dp-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={totpCode} onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))} placeholder="000000" />
            </div>
            <button type="submit" disabled={isLoading || !email.trim() || !password} className="dp-btn-primary w-full py-3">
              {isLoading ? (
                <>
                  <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />
                  Autenticando…
                </>
              ) : (
                'Acessar painel'
              )}
            </button>
          </form>

          <div className="mt-8 border-t border-white/10 pt-6 text-center text-sm text-dark-400">
            <p className="mb-2">
              <Link className="font-medium text-primary-300 underline-offset-4 hover:underline" href="/planos">Ver planos</Link>
              {' · '}
              <Link className="underline-offset-4 hover:underline" href="/termos">Termos</Link>
              {' · '}
              <Link className="underline-offset-4 hover:underline" href="/privacidade">Privacidade</Link>
              {' · '}
              <Link className="underline-offset-4 hover:underline" href="/uso-aceitavel">Uso aceitável</Link>
            </p>
            <p>
              É cliente?{' '}
              <Link className="font-medium text-primary-300 underline-offset-4 hover:underline" href="/cliente">
                Abrir portal do cliente
              </Link>
            </p>
          </div>
        </section>
      </div>
    </main>
  );
}
