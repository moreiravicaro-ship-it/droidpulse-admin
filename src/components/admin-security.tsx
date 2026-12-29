'use client';

import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { AlertTriangle, CheckCircle2, Loader2, ShieldCheck } from 'lucide-react';
import { API_URL } from '@/lib/api-url';
import { useAuthStore } from '@/lib/auth';

/**
 * Ativação/desativação do 2FA do administrador (backend TOTP existente).
 * O segredo e os códigos de recuperação só aparecem nesta tela, uma vez:
 * guarde offline (papel/cofre de senhas). Nunca registre em chat/repo.
 */
export function AdminSecurity() {
  const adminToken = useAuthStore((state) => state.adminToken);
  const logout = useAuthStore((state) => state.logout);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [secret, setSecret] = useState('');
  const [uri, setUri] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const client = useCallback(
    () => axios.create({ baseURL: API_URL, timeout: 30000, headers: { 'X-Admin-Token': adminToken || '' } }),
    [adminToken],
  );

  useEffect(() => {
    client()
      .get('/admin/2fa/status')
      .then((r) => setEnabled(Boolean(r.data?.totp_enabled)))
      .catch(() => setEnabled(null));
  }, [client]);

  async function run(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (err: any) {
      setError(err?.response?.data?.detail || fallback);
    } finally {
      setBusy(false);
    }
  }

  const setup = () =>
    run(async () => {
      const r = await client().post('/admin/2fa/setup');
      setSecret(r.data?.secret || '');
      setUri(r.data?.otpauth_uri || '');
      setMessage('Adicione a chave ao seu autenticador, guarde-a offline e confirme com sua senha de admin + código de 6 dígitos.');
    }, 'Não foi possível iniciar a ativação do 2FA.');

  const confirm = () =>
    run(async () => {
      const r = await client().post('/admin/2fa/confirm', { password, code });
      setRecoveryCodes(Array.isArray(r.data?.recovery_codes) ? r.data.recovery_codes : []);
      setEnabled(true);
      setSecret('');
      setUri('');
      setPassword('');
      setCode('');
      setMessage('2FA do admin ativado. Guarde os códigos de recuperação offline agora — eles não serão exibidos novamente. Depois, saia e entre de novo usando o código do autenticador.');
    }, 'Senha ou código 2FA inválido.');

  const disable = () =>
    run(async () => {
      await client().post('/admin/2fa/disable', { password, code });
      setEnabled(false);
      setRecoveryCodes([]);
      setPassword('');
      setCode('');
      setMessage('2FA do admin desativado. Faça login novamente.');
      setTimeout(logout, 1500);
    }, 'Senha ou código 2FA inválido.');

  return (
    <section aria-labelledby="admin-security-title" className="dp-card p-5 sm:p-6">
      <h2 id="admin-security-title" className="flex items-center gap-2 text-lg font-semibold text-white">
        <ShieldCheck aria-hidden="true" className="h-5 w-5 text-primary-300" />
        Segurança do administrador
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-dark-300">
        2FA (autenticador):{' '}
        <strong className="text-white">{enabled === null ? 'verificando…' : enabled ? 'ativado ✓' : 'desativado — ative antes de vender'}</strong>
      </p>
      <p className="mt-1 text-sm leading-relaxed text-dark-400">
        A chave e os códigos de recuperação aparecem só aqui, uma única vez. Guarde <strong>offline</strong> (papel ou
        cofre de senhas). Nunca cole em chat, e-mail ou repositório.
      </p>

      <div aria-live="polite" className="mt-4 space-y-3">
        {message && (
          <div role="status" className="dp-alert-success">
            <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{message}</p>
          </div>
        )}
        {error && (
          <div role="alert" className="dp-alert-error">
            <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{error}</p>
          </div>
        )}
      </div>

      {secret && (
        <div className="mt-4 rounded-lg bg-dark-800 p-3 text-sm">
          <p className="text-dark-300">Chave manual (digite no autenticador):</p>
          <code className="mt-1 block break-all font-mono text-green-300">{secret}</code>
          {uri && <p className="mt-2 break-all text-xs text-dark-400">{uri}</p>}
        </div>
      )}
      {recoveryCodes.length > 0 && (
        <div className="mt-4 rounded-lg bg-dark-800 p-3 text-sm" role="alert">
          <p className="font-medium text-amber-300">Códigos de recuperação — guarde agora, offline:</p>
          <ul className="mt-2 grid grid-cols-2 gap-1 font-mono text-green-300">
            {recoveryCodes.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="admin-2fa-password" className="dp-label">Senha do administrador</label>
          <input
            id="admin-2fa-password"
            className="dp-input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="admin-2fa-code" className="dp-label">Código do autenticador (6 dígitos)</label>
          <input
            id="admin-2fa-code"
            className="dp-input"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
            placeholder="000000"
          />
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {!enabled && !secret && (
          <button type="button" disabled={busy} onClick={setup} className="dp-btn-primary">
            {busy && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
            Ativar 2FA do admin
          </button>
        )}
        {!enabled && secret && (
          <button type="button" disabled={busy || !password || code.length !== 6} onClick={confirm} className="dp-btn-primary">
            Confirmar ativação
          </button>
        )}
        {enabled && (
          <button type="button" disabled={busy || !password || code.length !== 6} onClick={disable} className="dp-btn-danger">
            Desativar 2FA
          </button>
        )}
      </div>
    </section>
  );
}
