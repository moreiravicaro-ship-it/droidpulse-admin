'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Smartphone, Lock, Mail, AlertCircle, Loader2, Eye, EyeOff } from 'lucide-react';

interface LoginFormProps {
  onLogin: (email: string, password: string) => Promise<void>;
}

export function LoginForm({ onLogin }: LoginFormProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsLoading(true);
    try {
      await onLogin(email.trim(), password);
    } catch (err: any) {
      setError(err.response?.data?.detail || err.response?.data?.error || 'Falha na autenticação. Verifique e-mail e senha.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-dark-900 px-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-20 h-20 rounded-2xl bg-primary-600/20 mb-6">
            <Smartphone className="h-10 w-10 text-primary-400" />
          </div>
          <h1 className="text-3xl font-bold text-white mb-2">DroidPulse Cloud Admin</h1>
          <p className="text-dark-400">Painel administrativo da infraestrutura Android em nuvem</p>
        </div>
        <div className="bg-dark-800 rounded-2xl border border-dark-700 p-8 shadow-2xl">
          {error && (
            <div className="mb-6 flex items-center gap-3 p-4 bg-red-500/20 border border-red-500/30 rounded-lg text-red-400">
              <AlertCircle className="h-5 w-5 flex-shrink-0" />
              <p className="text-sm">{error}</p>
            </div>
          )}
          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-dark-300 mb-2">E-mail <span className="text-red-400">*</span></label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none"><Mail className="h-5 w-5 text-dark-400" /></div>
                <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="seu@email.com" className="w-full pl-10 pr-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500" disabled={isLoading} autoComplete="email" autoFocus />
              </div>
            </div>
            <div>
              <label htmlFor="password" className="block text-sm font-medium text-dark-300 mb-2">Senha <span className="text-red-400">*</span></label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none"><Lock className="h-5 w-5 text-dark-400" /></div>
                <input id="password" type={showPassword ? 'text' : 'password'} required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Sua senha" className="w-full pl-10 pr-12 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500" disabled={isLoading} autoComplete="current-password" />
                <button type="button" onClick={() => setShowPassword(!showPassword)} className="absolute right-3 top-1/2 -translate-y-1/2 text-dark-400 hover:text-white" aria-label={showPassword ? 'Ocultar senha' : 'Mostrar senha'}>
                  {showPassword ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                </button>
              </div>
            </div>
            <button type="submit" disabled={isLoading || !email.trim() || !password} className="w-full px-6 py-3 bg-primary-600 hover:bg-primary-700 disabled:bg-dark-600 disabled:cursor-not-allowed rounded-lg font-medium text-white transition-colors flex items-center justify-center gap-2">
              {isLoading ? <><Loader2 className="h-5 w-5 animate-spin" />Autenticando...</> : 'Acessar Painel'}
            </button>
          </form>
          <div className="mt-8 pt-6 border-t border-dark-700 text-center text-sm text-dark-400">
            <p>Acesso do administrador. Cliente? <Link className="text-primary-400" href="/cliente">Abrir portal do cliente</Link>.</p>
          </div>
        </div>
        <div className="mt-8 text-center text-xs text-dark-500">
          <p>DroidPulse Cloud Admin v8.0.0</p>
          <p className="mt-1">Infraestrutura Elástica de Dispositivos Android em Nuvem</p>
        </div>
      </div>
    </div>
  );
}
