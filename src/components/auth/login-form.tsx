'use client';

import { useState } from 'react';
import { Smartphone, Lock, AlertCircle, Loader2, Eye, EyeOff } from 'lucide-react';

interface LoginFormProps {
  onLogin: (token: string) => Promise<void>;
}

export function LoginForm({ onLogin }: LoginFormProps) {
  const [token, setToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [remember, setRemember] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedToken = token.trim();
    if (!trimmedToken) {
      setError('Token administrativo é obrigatório');
      return;
    }

    if (!trimmedToken.startsWith('drp_') && trimmedToken.length < 32) {
      setError('Token inválido. Use o token administrativo completo.');
      return;
    }

    setIsLoading(true);
    try {
      await onLogin(trimmedToken);
    } catch (err: any) {
      setError(err.response?.data?.error || 'Falha na autenticação. Verifique seu token.');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-dark-900 px-4">
      <div className="w-full max-w-md">
        {/* Logo */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-20 h-20 rounded-2xl bg-primary-600/20 mb-6">
            <Smartphone className="h-10 w-10 text-primary-400" />
          </div>
          <h1 className="text-3xl font-bold text-white mb-2">DroidPulse Cloud Admin</h1>
          <p className="text-dark-400">Painel administrativo da infraestrutura Android em nuvem</p>
        </div>

        {/* Login Card */}
        <div className="bg-dark-800 rounded-2xl border border-dark-700 p-8 shadow-2xl">
          {error && (
            <div className="mb-6 flex items-center gap-3 p-4 bg-red-500/20 border border-red-500/30 rounded-lg text-red-400">
              <AlertCircle className="h-5 w-5 flex-shrink-0" />
              <p className="text-sm">{error}</p>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label htmlFor="token" className="block text-sm font-medium text-dark-300 mb-2">
                Token Administrativo <span className="text-red-400">*</span>
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                  <Lock className="h-5 w-5 text-dark-400" />
                </div>
                <input
                  id="token"
                  type={showToken ? 'text' : 'password'}
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="drp_xxxxxxxxxxxxxxxx"
                  className="w-full pl-10 pr-12 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  disabled={isLoading}
                  autoComplete="off"
                  autoFocus
                />
                <button
                  type="button"
                  onClick={() => setShowToken(!showToken)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-dark-400 hover:text-white"
                  aria-label={showToken ? 'Ocultar token' : 'Mostrar token'}
                >
                  {showToken ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="w-4 h-4 rounded border-dark-600 bg-dark-700 text-primary-600 focus:ring-primary-500"
                />
                <span className="text-sm text-dark-300">Lembrar token</span>
              </label>
            </div>

            <button
              type="submit"
              disabled={isLoading || !token.trim()}
              className="w-full px-6 py-3 bg-primary-600 hover:bg-primary-700 disabled:bg-dark-600 disabled:cursor-not-allowed rounded-lg font-medium text-white transition-colors flex items-center justify-center gap-2"
            >
              {isLoading ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin" />
                  Autenticando...
                </>
              ) : (
                'Acessar Painel'
              )}
            </button>
          </form>

          <div className="mt-8 pt-6 border-t border-dark-700 space-y-4">
            <div className="text-center text-sm text-dark-400">
              <p>Não tem token de acesso?</p>
              <p className="mt-1">Entre em contato com o administrador do sistema.</p>
            </div>

            <div className="bg-dark-700/50 rounded-lg p-4 text-sm">
              <p className="text-dark-300 font-medium mb-2">Formato do token:</p>
              <code className="text-primary-400 font-mono">drp_xxxxxxxxxxxxxxxxxxxxxxxx</code>
              <p className="text-dark-400 mt-2">Mínimo 32 caracteres</p>
            </div>

            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="p-3 bg-dark-700/50 rounded-lg">
                <Smartphone className="h-6 w-6 text-blue-400 mx-auto mb-1" />
                <p className="text-xs text-dark-400">Dispositivos</p>
              </div>
              <div className="p-3 bg-dark-700/50 rounded-lg">
                <Lock className="h-6 w-6 text-green-400 mx-auto mb-1" />
                <p className="text-xs text-dark-400">Seguro</p>
              </div>
              <div className="p-3 bg-dark-700/50 rounded-lg">
                <Smartphone className="h-6 w-6 text-purple-400 mx-auto mb-1" />
                <p className="text-xs text-dark-400">Escalável</p>
              </div>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="mt-8 text-center text-xs text-dark-500">
          <p>DroidPulse Cloud Admin v8.0.0</p>
          <p className="mt-1">Infraestrutura Elástica de Dispositivos Android em Nuvem</p>
        </div>
      </div>
    </div>
  );
}