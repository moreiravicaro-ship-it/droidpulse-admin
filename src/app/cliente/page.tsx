'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  KeyRound,
  ListTodo,
  Loader2,
  LogOut,
  Play,
  RefreshCw,
  Send,
  Smartphone,
  Square,
} from 'lucide-react';
import { OrdersSection, ProfileSection, SupportSection, UsageCards } from '@/components/customer-sections';
import { API_URL } from '@/lib/api-url';
import { FALLBACK_PLANS, formatBrl } from '@/lib/plans';
import {
  EmptyState,
  FarmCapacityCard,
  ProviderPill,
  RemoteScreenPlaceholder,
  StatusPill,
  providerLabel,
  statusLabel,
} from '@/components/farm-status';

type Device = {
  id: number;
  instance_uid: string;
  status: string;
  provider?: string;
  provider_status?: string;
  proxy_status?: string;
  city_target: string;
  simulated?: boolean;
  total_data_mb?: number;
};
type License = {
  id: number;
  max_devices: number;
  status: string;
  expires_at: string;
  days_remaining: number;
  city_target: string;
};
type Task = {
  id: number;
  device_id: number;
  task_type: string;
  status: string;
  provider: string;
  simulated?: boolean;
  error?: string;
  result?: { message?: string } | null;
  created_at: string;
};
type Me = {
  customer: { email: string; name?: string; phone?: string };
  subscription?: { id: number; status: string; plan_name?: string; current_period_end?: string } | null;
  support?: { email?: string | null; whatsapp?: string | null; url?: string | null } | null;
  licenses: License[];
  devices: Device[];
  simulated: boolean;
  provider_mode: string;
};

const TASK_LABELS: Record<string, string> = {
  tiktok_routine: 'Rotina TikTok (abrir + rolar)',
  open_app: 'Abrir aplicativo',
  install_app: 'Instalar aplicativo',
  swipe: 'Rolar tela',
  tap: 'Tocar no centro da tela',
  wait: 'Esperar',
  device_start: 'Iniciar aparelho',
  device_stop: 'Parar aparelho',
};

function errorText(error: any, fallback: string) {
  return error?.response?.data?.detail || fallback;
}

export default function CustomerPage() {
  const [token, setToken] = useState<string | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [mode, setMode] = useState<'login' | 'register' | 'forgot' | 'reset'>('login');
  const [planSlug, setPlanSlug] = useState<string | null>(null);
  const [resetToken, setResetToken] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [totpCode, setTotpCode] = useState('');
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [name, setName] = useState('');
  const [licenseKey, setLicenseKey] = useState('');
  const [me, setMe] = useState<Me | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedDevice, setSelectedDevice] = useState<number | null>(null);
  const [taskType, setTaskType] = useState('tiktok_routine');
  const [packageName, setPackageName] = useState('com.zhiliaoapp.musically');
  const [apkUrl, setApkUrl] = useState('');
  const [repetitions, setRepetitions] = useState(5);
  const [seconds, setSeconds] = useState(5);
  const [busy, setBusy] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const api = useCallback(
    (authToken: string) =>
      axios.create({
        baseURL: API_URL,
        timeout: 30000,
        headers: { Authorization: `Bearer ${authToken}` },
      }),
    [],
  );

  const refresh = useCallback(
    async (authToken: string) => {
      const client = api(authToken);
      const [meResponse, tasksResponse] = await Promise.all([
        client.get('/customer/me'),
        client.get('/customer/tasks', { params: { page: 1, page_size: 50 } }),
      ]);
      setMe(meResponse.data);
      setTasks(tasksResponse.data.items || []);
      setSelectedDevice((current) => {
        const devices: Device[] = meResponse.data.devices || [];
        return devices.some((device) => device.id === current) ? current : devices[0]?.id ?? null;
      });
    },
    [api],
  );

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const plan = params.get('plan');
    if (plan) {
      setPlanSlug(plan);
      setMode('register');
    }
    const tokenParam = params.get('reset_token') || params.get('token');
    if (tokenParam) {
      setResetToken(tokenParam);
      window.history.replaceState({}, '', window.location.pathname);
      setMode('reset');
    }
  }, []);

  useEffect(() => {
    const saved = sessionStorage.getItem('droidpulse-customer-token');
    if (!saved) {
      setCheckingSession(false);
      return;
    }
    setToken(saved);
    refresh(saved)
      .catch(() => {
        sessionStorage.removeItem('droidpulse-customer-token');
        setToken(null);
        setMe(null);
      })
      .finally(() => setCheckingSession(false));
  }, [refresh]);

  useEffect(() => {
    if (!token || !me) return;
    const timer = setInterval(() => refresh(token).catch(() => undefined), 5000);
    return () => clearInterval(timer);
  }, [token, me, refresh]);

  async function manualRefresh() {
    if (!token) return;
    setRefreshing(true);
    setError(null);
    try {
      await refresh(token);
      setMessage('Dados atualizados.');
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível atualizar. Verifique sua conexão e tente de novo.'));
    } finally {
      setRefreshing(false);
    }
  }

  async function submitAuth(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (mode === 'forgot') {
        try {
          const response = await axios.post(`${API_URL}/customer/forgot-password`, { email }, { timeout: 30000 });
          setMessage(
            [response.data?.message, response.data?.instructions].filter(Boolean).join(' ') ||
              'Se houver uma conta com esse e-mail, a recuperação será orientada pelo suporte.',
          );
        } catch (err: any) {
          if ([404, 405, 501].includes(err?.response?.status)) {
            setError('A recuperação automática ainda não foi habilitada neste ambiente. Fale com o suporte pelo contato da contratação para redefinir sua senha.');
          } else { throw err; }
        }
        return;
      }
      if (mode === 'reset') {
        try {
          await axios.post(`${API_URL}/customer/reset-password`, { token: resetToken, new_password: password }, { timeout: 30000 });
          setPassword('');
          setMode('login');
          setMessage('Senha redefinida. Entre com a nova senha.');
        } catch (err: any) {
          if ([404, 405, 501].includes(err?.response?.status)) {
            setError('A redefinição pelo link ainda não foi habilitada neste ambiente. Fale com o suporte.');
          } else { throw err; }
        }
        return;
      }
      const endpoint = mode === 'register' ? '/customer/register' : '/customer/login';
      const payload =
        mode === 'register'
          ? { email, password, name: name || undefined, license_key: licenseKey || undefined, accept_terms: acceptTerms, accept_privacy: acceptTerms }
          : { email, password, totp_code: totpCode || undefined };
      const response = await axios.post(`${API_URL}${endpoint}`, payload, { timeout: 30000 });
      if (!response.data.access_token) { setMessage(response.data.message || 'Cadastro recebido. Tente entrar.'); setMode('login'); return; }
      sessionStorage.setItem('droidpulse-customer-token', response.data.access_token);
      setToken(response.data.access_token);
      await refresh(response.data.access_token);
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível entrar. Confira e-mail e senha.'));
    } finally {
      setBusy(false);
    }
  }

  async function activate() {
    if (!token || !licenseKey.trim()) return;
    setBusy(true);
    setBusyAction('activate');
    setError(null);
    setMessage(null);
    try {
      await api(token).post('/customer/activate-license', { license_key: licenseKey.trim() });
      setLicenseKey('');
      setMessage('Licença ativada. Seus aparelhos já aparecem abaixo.');
      await refresh(token);
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível ativar a licença. Confira a chave e tente de novo.'));
    } finally {
      setBusy(false);
      setBusyAction(null);
    }
  }

  async function deviceAction(deviceId: number, action: 'start' | 'stop') {
    if (!token) return;
    setBusy(true);
    setBusyAction(`${action}-${deviceId}`);
    setError(null);
    setMessage(null);
    try {
      await api(token).post(`/customer/devices/${deviceId}/${action}`);
      setMessage(
        action === 'start'
          ? `Aparelho #${deviceId} entrou na fila para iniciar.`
          : `Aparelho #${deviceId} entrou na fila para parar.`,
      );
      await refresh(token);
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível enviar o comando. Tente de novo em instantes.'));
    } finally {
      setBusy(false);
      setBusyAction(null);
    }
  }

  async function createTask(event: React.FormEvent) {
    event.preventDefault();
    if (!token || !selectedDevice) return;
    setBusy(true);
    setBusyAction('task');
    setError(null);
    setMessage(null);
    try {
      await api(token).post('/customer/tasks', {
        device_id: selectedDevice,
        task_type: taskType,
        package_name: packageName || undefined,
        apk_url: apkUrl || undefined,
        repetitions,
        seconds,
        interval_seconds: 8,
        direction: 'BOTTOM_TO_TOP',
        x: 540,
        y: 960,
        width: 1080,
        height: 1920,
      });
      setMessage('Tarefa colocada na fila. O status atualiza automaticamente a cada poucos segundos.');
      await refresh(token);
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível criar a tarefa. Confira os campos e tente de novo.'));
    } finally {
      setBusy(false);
      setBusyAction(null);
    }
  }

  function logout() {
    if (token) void api(token).post('/customer/logout').catch(() => undefined);
    sessionStorage.removeItem('droidpulse-customer-token');
    setToken(null);
    setMe(null);
    setTasks([]);
    setMessage(null);
    setError(null);
  }

  if (checkingSession) {
    return (
      <main className="dp-shell flex items-center justify-center px-4" aria-busy="true">
        <div role="status" aria-live="polite" className="flex flex-col items-center gap-3 text-center">
          <Loader2 aria-hidden="true" className="h-10 w-10 animate-spin text-primary-400" />
          <p className="text-sm text-dark-300">Verificando sua sessão…</p>
        </div>
      </main>
    );
  }

  if (!token || !me) {
    return (
      <main className="dp-shell px-4 py-10">
        <div className="mx-auto w-full max-w-md">
          <div className="mb-8 text-center">
            <span className="inline-flex rounded-2xl bg-primary-600/20 p-3">
              <Smartphone aria-hidden="true" className="h-9 w-9 text-primary-300" />
            </span>
            <h1 className="mt-4 text-3xl font-bold tracking-tight text-white">DroidPulse Cliente</h1>
            <p className="mt-2 text-dark-300">
              Controle seus celulares Android da farm: inicie, pare e envie tarefas.
            </p>
          </div>

          <section aria-labelledby="customer-auth-title" className="dp-card p-6 sm:p-8">
            <h2 id="customer-auth-title" className="sr-only">
              {mode === 'register' ? 'Criar conta' : mode === 'forgot' ? 'Recuperar senha' : mode === 'reset' ? 'Redefinir senha' : 'Entrar'}
            </h2>
            {planSlug && (mode === 'register' || mode === 'login') && (
              <div className="dp-alert-warning mb-5">
                <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
                <p>
                  Plano selecionado:{' '}
                  <strong>
                    {FALLBACK_PLANS.find((plan) => plan.slug === planSlug)?.name ?? planSlug}
                    {FALLBACK_PLANS.find((plan) => plan.slug === planSlug)
                      ? ` — ${formatBrl(FALLBACK_PLANS.find((plan) => plan.slug === planSlug)?.priceBrl)}/mês`
                      : ''}
                  </strong>
                  . Crie sua conta (ou entre) e faça o pedido na seção de assinatura; o pagamento é Pix manual com aprovação.
                </p>
              </div>
            )}
            {(mode === 'login' || mode === 'register') && (
            <div role="group" aria-label="Entrar ou criar conta" className="mb-6 grid grid-cols-2 gap-1 rounded-xl bg-dark-700/70 p-1">
              {(
                [
                  ['login', 'Entrar'],
                  ['register', 'Criar conta'],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={mode === value}
                  onClick={() => {
                    setMode(value);
                    setError(null);
                  }}
                  className={`min-h-[2.75rem] rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
                    mode === value ? 'bg-primary-600 text-white shadow' : 'text-dark-300 hover:text-white'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            )}

            {message && (
              <div role="status" className="dp-alert-success mb-5">
                <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
                <p>{message}</p>
              </div>
            )}
            {error && (
              <div role="alert" className="dp-alert-error mb-5">
                <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
                <p>{error}</p>
              </div>
            )}

            <form onSubmit={submitAuth} className="space-y-4" aria-busy={busy}>
              {mode === 'register' && (
                <div>
                  <label htmlFor="customer-name" className="dp-label">
                    Seu nome
                  </label>
                  <input
                    id="customer-name"
                    className="dp-input"
                    placeholder="Como podemos te chamar?"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    autoComplete="name"
                    disabled={busy}
                  />
                </div>
              )}
              {mode !== 'reset' && (
              <div>
                <label htmlFor="customer-email" className="dp-label">
                  E-mail da licença <span aria-hidden="true" className="text-red-400">*</span>
                </label>
                <input
                  id="customer-email"
                  className="dp-input"
                  type="email"
                  required
                  placeholder="voce@email.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  disabled={busy}
                />
              </div>
              )}
              {mode !== 'forgot' && (
              <div>
                <label htmlFor="customer-password" className="dp-label">
                  {mode === 'reset' ? 'Nova senha' : 'Senha'} <span aria-hidden="true" className="text-red-400">*</span>
                </label>
                <input
                  id="customer-password"
                  className="dp-input"
                  type="password"
                  required
                  minLength={mode === 'register' || mode === 'reset' ? 8 : 1}
                  placeholder={mode === 'register' || mode === 'reset' ? 'Mínimo de 10 caracteres, letras e números' : 'Sua senha'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={mode === 'register' || mode === 'reset' ? 'new-password' : 'current-password'}
                  aria-describedby={mode === 'register' || mode === 'reset' ? 'customer-password-hint' : undefined}
                  disabled={busy}
                />
                {(mode === 'register' || mode === 'reset') && (
                  <p id="customer-password-hint" className="mt-1.5 text-xs text-dark-400">
                    Use pelo menos 8 caracteres.
                  </p>
                )}
              </div>
              )}
              {mode === 'register' && (
                <div>
                  <label htmlFor="customer-license" className="dp-label">
                    Chave da licença (opcional agora)
                  </label>
                  <input
                    id="customer-license"
                    className="dp-input font-mono"
                    placeholder="drp_…"
                    value={licenseKey}
                    onChange={(e) => setLicenseKey(e.target.value)}
                    aria-describedby="customer-license-hint"
                    disabled={busy}
                  />
                  <p id="customer-license-hint" className="mt-1.5 text-xs text-dark-400">
                    Se já recebeu a chave, cole aqui para ativar seus aparelhos de uma vez. Dá para ativar depois também.
                  </p>
                </div>
              )}
              {(mode === 'login') && (
                <div>
                  <label htmlFor="customer-totp" className="dp-label">Código 2FA (se ativado)</label>
                  <input id="customer-totp" className="dp-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={totpCode} onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ''))} placeholder="000000" />
                </div>
              )}
              {mode === 'register' && (
                <label className="flex items-start gap-2 text-sm text-dark-300">
                  <input type="checkbox" required checked={acceptTerms} onChange={(e) => setAcceptTerms(e.target.checked)} className="mt-1" />
                  <span>Li e aceito os <Link className="underline" href="/termos">Termos</Link> e a <Link className="underline" href="/privacidade">Política de Privacidade</Link>. Não informe CPF, documento ou cartão no portal.</span>
                </label>
              )}
              <button type="submit" disabled={busy} className="dp-btn-primary w-full py-3">
                {busy && <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />}
                {busy ? 'Aguarde…' : mode === 'register' ? 'Criar conta e entrar' : mode === 'forgot' ? 'Enviar instruções de recuperação' : mode === 'reset' ? 'Redefinir senha' : 'Entrar'}
              </button>
              {mode === 'login' && (
                <button type="button" onClick={() => { setMode('forgot'); setError(null); setMessage(null); }} className="w-full text-center text-sm font-medium text-primary-300 underline-offset-4 hover:underline">
                  Esqueci minha senha
                </button>
              )}
              {(mode === 'forgot' || mode === 'reset') && (
                <button type="button" onClick={() => { setMode('login'); setError(null); }} className="w-full text-center text-sm font-medium text-primary-300 underline-offset-4 hover:underline">
                  Voltar para entrar
                </button>
              )}
            </form>

            <p className="mt-6 border-t border-white/10 pt-5 text-center text-sm text-dark-400">
              <span className="mb-2 block">
                Ainda não assina?{' '}
                <Link className="font-medium text-primary-300 underline-offset-4 hover:underline" href="/planos">Ver planos</Link>
                {' · '}
                <Link className="underline-offset-4 hover:underline" href="/termos">Termos</Link>
                {' · '}
                <Link className="underline-offset-4 hover:underline" href="/privacidade">Privacidade</Link>
              </span>
              Administrador?{' '}
              <Link className="font-medium text-primary-300 underline-offset-4 hover:underline" href="/">
                Abrir painel admin
              </Link>
            </p>
          </section>
        </div>
      </main>
    );
  }

  const runningDevices = me.devices.filter((device) => device.status === 'running').length;
  const queuedTasks = tasks.filter((task) => ['queued', 'running', 'submitted'].includes(task.status)).length;

  return (
    <div className="dp-shell">
      <a
        href="#customer-main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-primary-600 focus:px-4 focus:py-2 focus:text-white"
      >
        Pular para o conteúdo
      </a>

      <header className="sticky top-0 z-40 border-b border-white/10 bg-dark-900/85 backdrop-blur">
        <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <span className="rounded-xl bg-primary-600/20 p-2 text-primary-300">
              <Smartphone aria-hidden="true" className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <h1 className="text-lg font-bold leading-tight text-white">Meus celulares</h1>
              <p className="max-w-[16rem] truncate text-xs text-dark-400 sm:max-w-none">
                {me.customer.name ? `${me.customer.name} · ` : ''}
                {me.customer.email}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/planos" className="dp-btn-ghost">Planos</Link>
            <ProviderPill provider={me.provider_mode} />
            <button type="button" onClick={manualRefresh} disabled={refreshing} className="dp-btn-ghost">
              <RefreshCw aria-hidden="true" className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">{refreshing ? 'Atualizando…' : 'Atualizar'}</span>
            </button>
            <button type="button" onClick={logout} className="dp-btn-danger">
              <LogOut aria-hidden="true" className="h-4 w-4" />
              Sair
            </button>
          </div>
        </div>
      </header>

      <main id="customer-main" className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <div aria-live="polite" className="space-y-4">
          {me.simulated && (
            <div className="dp-alert-warning">
              <FlaskConical aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>
                <strong>Modo simulação:</strong> suas tarefas são registradas e concluídas sem custo, mas nenhum
                Android real é acionado ainda. Quando o aparelho real (VMOS/redroid) for vinculado, este aviso some.
              </p>
            </div>
          )}
          {me.subscription && me.subscription.status === 'suspended' && (
            <div role="alert" className="dp-alert-error">
              <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>
                <strong>Assinatura suspensa</strong>
                {me.subscription.plan_name ? ` (${me.subscription.plan_name})` : ''}. Aparelhos e tarefas podem
                ficar indisponíveis até a regularização — fale com o suporte abaixo.
              </p>
            </div>
          )}
          {me.subscription && ['pending_payment', 'pending_approval'].includes(me.subscription.status) && (
            <div className="dp-alert-warning">
              <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>
                Você tem um pedido <strong>{statusLabel(me.subscription.status).toLowerCase()}</strong>
                {me.subscription.plan_name ? ` do plano ${me.subscription.plan_name}` : ''}. Veja as instruções de
                Pix na seção <a href="#pedidos" className="font-medium underline underline-offset-4">Assinatura e pedidos</a>;
                a liberação é manual após a conferência.
              </p>
            </div>
          )}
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

        <FarmCapacityCard
          providerMode={me.provider_mode}
          runningDevices={runningDevices}
          totalDevices={me.devices.length}
          queuedTasks={queuedTasks}
        />

        <nav aria-label="Seções do portal" className="scrollbar-hide -mx-1 overflow-x-auto px-1">
          <ul className="flex min-w-max gap-2 text-sm">
            {[
              ['#licenca', 'Licença'],
              ['#aparelhos', 'Aparelhos'],
              ['#tarefas', 'Nova tarefa'],
              ['#historico', 'Histórico'],
              ['#pedidos', 'Assinatura'],
              ['#perfil', 'Perfil'],
              ['#suporte', 'Suporte'],
            ].map(([href, label]) => (
              <li key={href}>
                <a href={href} className="dp-btn-ghost min-h-0 px-3.5 py-2">{label}</a>
              </li>
            ))}
          </ul>
        </nav>

        <UsageCards
          devicesTotal={me.devices.length}
          devicesRunning={runningDevices}
          tasksTotal={tasks.length}
          tasksCompleted={tasks.filter((task) => task.status === 'completed').length}
          tasksQueued={queuedTasks}
          dataMb={
            me.devices.some((device) => typeof device.total_data_mb === 'number')
              ? me.devices.reduce((sum, device) => sum + (device.total_data_mb ?? 0), 0)
              : null
          }
        />

        <section id="licenca" aria-labelledby="customer-license-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
          <h2 id="customer-license-title" className="flex items-center gap-2 text-lg font-semibold text-white">
            <KeyRound aria-hidden="true" className="h-5 w-5 text-primary-300" />
            Minha licença
          </h2>

          {me.licenses.length === 0 ? (
            <p className="mt-3 text-sm leading-relaxed text-dark-300">
              Nenhuma licença ativada ainda. Cole a chave que você recebeu (começa com{' '}
              <code className="rounded bg-dark-700 px-1.5 py-0.5 font-mono text-dark-100">drp_</code>) para liberar
              seus aparelhos.
            </p>
          ) : (
            <ul className="mt-4 grid gap-3 sm:grid-cols-2">
              {me.licenses.map((license) => (
                <li key={license.id} className="rounded-xl bg-dark-700/50 p-4 ring-1 ring-inset ring-white/5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="font-semibold text-white">{license.max_devices} aparelho(s)</p>
                    <StatusPill status={license.status} />
                  </div>
                  <p className="mt-2 text-sm text-dark-300">
                    {license.days_remaining} dia(s) restantes · cidade alvo: {license.city_target}
                  </p>
                  <p className="mt-1 text-xs text-dark-400">
                    Expira em {new Date(license.expires_at).toLocaleDateString('pt-BR')}
                  </p>
                </li>
              ))}
            </ul>
          )}

          <div className="mt-5">
            <label htmlFor="activate-license" className="dp-label">
              {me.licenses.length === 0 ? 'Ativar minha licença' : 'Ativar outra licença'}
            </label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="activate-license"
                className="dp-input font-mono"
                placeholder="Cole a chave drp_…"
                value={licenseKey}
                onChange={(e) => setLicenseKey(e.target.value)}
                disabled={busy}
                autoComplete="off"
              />
              <button
                type="button"
                disabled={busy || !licenseKey.trim()}
                onClick={activate}
                className="dp-btn-primary flex-shrink-0"
              >
                {busyAction === 'activate' && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
                Ativar licença
              </button>
            </div>
          </div>
        </section>

        <OrdersSection token={token} initialPlanSlug={planSlug} onChanged={() => refresh(token).catch(() => undefined)} />

        <section id="aparelhos" aria-labelledby="customer-devices-title" className="scroll-mt-24">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 id="customer-devices-title" className="text-lg font-semibold text-white">
                Meus aparelhos
              </h2>
              <p className="mt-0.5 text-sm text-dark-400">
                {me.devices.length === 0
                  ? 'Nenhum aparelho liberado ainda.'
                  : `${runningDevices} de ${me.devices.length} rodando agora. O status atualiza sozinho.`}
              </p>
            </div>
          </div>

          {me.devices.length === 0 ? (
            <div className="dp-card">
              <EmptyState
                icon={Smartphone}
                title="Nenhum aparelho por aqui ainda"
                description="Ative sua licença acima para os aparelhos aparecerem. Se já ativou e nada mudou, toque em Atualizar ou fale com o suporte."
              />
            </div>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {me.devices.map((device) => {
                const simulated = device.simulated ?? (device.provider ?? 'simulated').toLowerCase() === 'simulated';
                const transitioning = device.status === 'starting' || device.status === 'stopping';
                const canStart = !busy && !transitioning && device.status !== 'running';
                const canStop = !busy && !transitioning && device.status === 'running';
                return (
                  <li key={device.id} className="dp-card flex flex-col p-5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="font-semibold text-white">Aparelho #{device.id}</h3>
                        <p className="mt-0.5 break-all font-mono text-xs text-dark-400">{device.instance_uid}</p>
                      </div>
                      <StatusPill status={device.status} pulse={device.status === 'running' || transitioning} />
                    </div>

                    <div className="mt-4">
                      <RemoteScreenPlaceholder
                        simulated={simulated}
                        compact
                        label={`Tela remota do aparelho ${device.id} indisponível: ${
                          simulated ? 'aguardando aparelho real, ' : ''
                        }streaming não configurado`}
                      />
                    </div>

                    <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
                      <div>
                        <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Provedor</dt>
                        <dd className="mt-0.5 text-dark-100">{providerLabel(device.provider)}</dd>
                      </div>
                      <div>
                        <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Cidade</dt>
                        <dd className="mt-0.5 text-dark-100">{device.city_target}</dd>
                      </div>
                      <div>
                        <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Provisionamento</dt>
                        <dd className="mt-0.5 text-dark-100">{statusLabel(device.provider_status)}</dd>
                      </div>
                      <div>
                        <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Proxy</dt>
                        <dd className="mt-0.5 text-dark-100">{statusLabel(device.proxy_status)}</dd>
                      </div>
                    </dl>

                    <div className="mt-auto grid grid-cols-2 gap-2 pt-5">
                      <button
                        type="button"
                        disabled={!canStart}
                        onClick={() => deviceAction(device.id, 'start')}
                        className="dp-btn-success"
                        aria-label={`Iniciar aparelho ${device.id}`}
                      >
                        {busyAction === `start-${device.id}` ? (
                          <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
                        ) : (
                          <Play aria-hidden="true" className="h-4 w-4" />
                        )}
                        Iniciar
                      </button>
                      <button
                        type="button"
                        disabled={!canStop}
                        onClick={() => deviceAction(device.id, 'stop')}
                        className="dp-btn-ghost"
                        aria-label={`Parar aparelho ${device.id}`}
                      >
                        {busyAction === `stop-${device.id}` ? (
                          <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
                        ) : (
                          <Square aria-hidden="true" className="h-4 w-4" />
                        )}
                        Parar
                      </button>
                    </div>
                    {transitioning && (
                      <p role="status" className="mt-2 text-center text-xs text-dark-400">
                        {device.status === 'starting' ? 'Iniciando…' : 'Parando…'} aguarde o status atualizar.
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section id="tarefas" aria-labelledby="customer-task-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
          <h2 id="customer-task-title" className="flex items-center gap-2 text-lg font-semibold text-white">
            <Send aria-hidden="true" className="h-5 w-5 text-primary-300" />
            Nova tarefa
          </h2>
          <p className="mt-1 text-sm text-dark-400">
            Escolha o aparelho e a ação. A tarefa entra na fila e você acompanha o resultado no histórico abaixo.
          </p>

          {me.devices.length === 0 ? (
            <EmptyState
              icon={ListTodo}
              title="Sem aparelhos, sem tarefas"
              description="Ative uma licença para liberar um aparelho e poder enviar tarefas para ele."
            />
          ) : (
            <form onSubmit={createTask} className="mt-5 grid gap-4 md:grid-cols-2" aria-busy={busy}>
              <div>
                <label htmlFor="task-device" className="dp-label">
                  Aparelho
                </label>
                <select
                  id="task-device"
                  className="dp-input"
                  value={selectedDevice ?? ''}
                  onChange={(e) => setSelectedDevice(Number(e.target.value))}
                  disabled={busy}
                >
                  {me.devices.map((device) => (
                    <option key={device.id} value={device.id}>
                      Aparelho #{device.id} — {statusLabel(device.status)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="task-type" className="dp-label">
                  O que fazer?
                </label>
                <select
                  id="task-type"
                  className="dp-input"
                  value={taskType}
                  onChange={(e) => setTaskType(e.target.value)}
                  disabled={busy}
                >
                  <option value="tiktok_routine">Rotina TikTok (abrir + rolar)</option>
                  <option value="open_app">Abrir aplicativo/TikTok</option>
                  <option value="install_app">Instalar aplicativo</option>
                  <option value="swipe">Rolar tela</option>
                  <option value="tap">Tocar no centro da tela</option>
                  <option value="wait">Esperar</option>
                </select>
              </div>

              {(taskType === 'install_app' || taskType === 'open_app') && (
                <div>
                  <label htmlFor="task-package" className="dp-label">
                    Pacote Android
                  </label>
                  <input
                    id="task-package"
                    className="dp-input font-mono"
                    value={packageName}
                    onChange={(e) => setPackageName(e.target.value)}
                    aria-describedby="task-package-hint"
                    disabled={busy}
                  />
                  <p id="task-package-hint" className="mt-1.5 text-xs text-dark-400">
                    Ex.: com.zhiliaoapp.musically é o TikTok.
                  </p>
                </div>
              )}
              {taskType === 'install_app' && (
                <div>
                  <label htmlFor="task-apk" className="dp-label">
                    URL HTTPS do APK
                  </label>
                  <input
                    id="task-apk"
                    type="url"
                    className="dp-input"
                    placeholder="https://…"
                    value={apkUrl}
                    onChange={(e) => setApkUrl(e.target.value)}
                    aria-describedby="task-apk-hint"
                    disabled={busy}
                  />
                  <p id="task-apk-hint" className="mt-1.5 text-xs text-dark-400">
                    Obrigatória quando o provedor real estiver ativo.
                  </p>
                </div>
              )}
              {taskType === 'tiktok_routine' && (
                <div>
                  <label htmlFor="task-repetitions" className="dp-label">
                    Quantidade de rolagens
                  </label>
                  <input
                    id="task-repetitions"
                    className="dp-input"
                    type="number"
                    min={1}
                    max={100}
                    value={repetitions}
                    onChange={(e) => setRepetitions(Number(e.target.value))}
                    disabled={busy}
                  />
                </div>
              )}
              {taskType === 'wait' && (
                <div>
                  <label htmlFor="task-seconds" className="dp-label">
                    Segundos de espera
                  </label>
                  <input
                    id="task-seconds"
                    className="dp-input"
                    type="number"
                    min={0}
                    max={3600}
                    value={seconds}
                    onChange={(e) => setSeconds(Number(e.target.value))}
                    disabled={busy}
                  />
                </div>
              )}

              <button
                type="submit"
                disabled={busy || !selectedDevice}
                className="dp-btn-primary py-3 md:col-span-2"
              >
                {busyAction === 'task' ? (
                  <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />
                ) : (
                  <Send aria-hidden="true" className="h-4 w-4" />
                )}
                {busyAction === 'task' ? 'Enviando…' : 'Enviar para a fila'}
              </button>
            </form>
          )}
        </section>

        <section id="historico" aria-labelledby="customer-history-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
          <h2 id="customer-history-title" className="flex items-center gap-2 text-lg font-semibold text-white">
            <ListTodo aria-hidden="true" className="h-5 w-5 text-primary-300" />
            Histórico de tarefas
          </h2>

          {tasks.length === 0 ? (
            <EmptyState
              icon={ListTodo}
              title="Nenhuma tarefa ainda"
              description="Envie a primeira tarefa no formulário acima e acompanhe o resultado aqui."
            />
          ) : (
            <ul className="mt-4 space-y-3">
              {tasks.map((task) => (
                <li key={task.id} className="rounded-xl bg-dark-700/50 p-4 ring-1 ring-inset ring-white/5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium text-white">
                      {TASK_LABELS[task.task_type] ?? task.task_type}{' '}
                      <span className="text-sm font-normal text-dark-400">
                        · aparelho #{task.device_id} · tarefa #{task.id}
                      </span>
                    </p>
                    <StatusPill status={task.status} pulse={task.status === 'running'} />
                  </div>
                  <p className="mt-1.5 text-xs text-dark-400">
                    {providerLabel(task.provider)}
                    {task.created_at
                      ? ` · ${new Date(task.created_at).toLocaleString('pt-BR', {
                          day: '2-digit',
                          month: '2-digit',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}`
                      : ''}
                  </p>
                  {task.result?.message && <p className="mt-2 text-sm text-dark-200">{task.result.message}</p>}
                  {task.error && (
                    <p role="alert" className="mt-2 flex items-start gap-2 text-sm text-red-300">
                      <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 flex-shrink-0" />
                      {task.error}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <ProfileSection
          token={token}
          email={me.customer.email}
          initialName={me.customer.name}
          initialPhone={me.customer.phone}
          onNameChanged={() => refresh(token).catch(() => undefined)}
          onTokenChanged={(newToken) => {
            sessionStorage.setItem('droidpulse-customer-token', newToken);
            setToken(newToken);
          }}
        />
        <SupportSection apiSupport={me.support} />
      </main>
    </div>
  );
}
