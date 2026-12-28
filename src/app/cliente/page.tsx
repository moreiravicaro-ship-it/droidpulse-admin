'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { Loader2, LogOut, Play, RefreshCw, Smartphone, Square } from 'lucide-react';

const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

type Device = {
  id: number;
  instance_uid: string;
  status: string;
  provider?: string;
  provider_status?: string;
  proxy_status?: string;
  city_target: string;
  simulated?: boolean;
};
type License = { id: number; max_devices: number; status: string; expires_at: string; days_remaining: number; city_target: string };
type Task = { id: number; device_id: number; task_type: string; status: string; provider: string; simulated?: boolean; error?: string; result?: { message?: string } | null; created_at: string };
type Me = { customer: { email: string; name?: string }; licenses: License[]; devices: Device[]; simulated: boolean; provider_mode: string };

function errorText(error: any, fallback: string) {
  return error?.response?.data?.detail || fallback;
}

export default function CustomerPage() {
  const [token, setToken] = useState<string | null>(null);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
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
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const api = useCallback((authToken: string) => axios.create({
    baseURL: API_URL,
    timeout: 30000,
    headers: { Authorization: `Bearer ${authToken}` },
  }), []);

  const refresh = useCallback(async (authToken: string) => {
    const client = api(authToken);
    const [meResponse, tasksResponse] = await Promise.all([
      client.get('/customer/me'),
      client.get('/customer/tasks', { params: { page: 1, page_size: 50 } }),
    ]);
    setMe(meResponse.data);
    setTasks(tasksResponse.data.items || []);
    setSelectedDevice((current) => current || meResponse.data.devices?.[0]?.id || null);
  }, [api]);

  useEffect(() => {
    const saved = localStorage.getItem('droidpulse-customer-token');
    if (saved) {
      setToken(saved);
      refresh(saved).catch(() => {
        localStorage.removeItem('droidpulse-customer-token');
        setToken(null);
      });
    }
  }, [refresh]);

  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => refresh(token).catch(() => undefined), 5000);
    return () => clearInterval(timer);
  }, [token, refresh]);

  async function submitAuth(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError(null); setMessage(null);
    try {
      const endpoint = mode === 'register' ? '/customer/register' : '/customer/login';
      const payload = mode === 'register'
        ? { email, password, name: name || undefined, license_key: licenseKey || undefined }
        : { email, password };
      const response = await axios.post(`${API_URL}${endpoint}`, payload, { timeout: 30000 });
      localStorage.setItem('droidpulse-customer-token', response.data.access_token);
      setToken(response.data.access_token);
      await refresh(response.data.access_token);
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível entrar.'));
    } finally { setBusy(false); }
  }

  async function activate() {
    if (!token || !licenseKey.trim()) return;
    setBusy(true); setError(null);
    try {
      await api(token).post('/customer/activate-license', { license_key: licenseKey.trim() });
      setLicenseKey('');
      setMessage('Licença ativada. Seus aparelhos já aparecem abaixo.');
      await refresh(token);
    } catch (err: any) { setError(errorText(err, 'Não foi possível ativar a licença.')); }
    finally { setBusy(false); }
  }

  async function deviceAction(deviceId: number, action: 'start' | 'stop') {
    if (!token) return;
    setBusy(true); setError(null);
    try {
      await api(token).post(`/customer/devices/${deviceId}/${action}`);
      setMessage(action === 'start' ? 'Aparelho entrando na fila para iniciar.' : 'Aparelho entrando na fila para parar.');
      await refresh(token);
    } catch (err: any) { setError(errorText(err, 'Não foi possível enviar o comando.')); }
    finally { setBusy(false); }
  }

  async function createTask(event: React.FormEvent) {
    event.preventDefault();
    if (!token || !selectedDevice) return;
    setBusy(true); setError(null);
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
      setMessage('Tarefa colocada na fila. O status atualiza automaticamente.');
      await refresh(token);
    } catch (err: any) { setError(errorText(err, 'Não foi possível criar a tarefa.')); }
    finally { setBusy(false); }
  }

  function logout() {
    localStorage.removeItem('droidpulse-customer-token');
    setToken(null); setMe(null); setTasks([]);
  }

  const inputClass = 'w-full rounded-lg border border-dark-600 bg-dark-700 px-4 py-3 text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none';

  if (!token || !me) {
    return (
      <main className="min-h-screen bg-dark-900 px-4 py-10 text-white">
        <div className="mx-auto max-w-md">
          <div className="mb-8 text-center">
            <Smartphone className="mx-auto mb-4 h-12 w-12 text-primary-400" />
            <h1 className="text-3xl font-bold">DroidPulse Cliente</h1>
            <p className="mt-2 text-dark-400">Controle seus celulares Android na nuvem de casa.</p>
          </div>
          <div className="rounded-2xl border border-dark-700 bg-dark-800 p-6">
            <div className="mb-5 grid grid-cols-2 gap-2">
              <button className={`rounded-lg px-4 py-2 ${mode === 'login' ? 'bg-primary-600' : 'bg-dark-700'}`} onClick={() => setMode('login')}>Entrar</button>
              <button className={`rounded-lg px-4 py-2 ${mode === 'register' ? 'bg-primary-600' : 'bg-dark-700'}`} onClick={() => setMode('register')}>Criar conta</button>
            </div>
            {error && <p className="mb-4 rounded-lg bg-red-500/20 p-3 text-sm text-red-300">{error}</p>}
            <form onSubmit={submitAuth} className="space-y-4">
              {mode === 'register' && <input className={inputClass} placeholder="Seu nome" value={name} onChange={(e) => setName(e.target.value)} />}
              <input className={inputClass} type="email" required placeholder="E-mail da licença" value={email} onChange={(e) => setEmail(e.target.value)} />
              <input className={inputClass} type="password" required minLength={mode === 'register' ? 8 : 1} placeholder="Senha" value={password} onChange={(e) => setPassword(e.target.value)} />
              {mode === 'register' && <input className={inputClass} placeholder="Chave da licença drp_... (opcional agora)" value={licenseKey} onChange={(e) => setLicenseKey(e.target.value)} />}
              <button disabled={busy} className="flex w-full items-center justify-center gap-2 rounded-lg bg-primary-600 px-4 py-3 font-medium hover:bg-primary-700 disabled:opacity-60">
                {busy && <Loader2 className="h-5 w-5 animate-spin" />}{mode === 'register' ? 'Criar conta e entrar' : 'Entrar'}
              </button>
            </form>
            <p className="mt-5 text-center text-sm text-dark-400">Administrador? <Link className="text-primary-400" href="/">Abrir painel admin</Link></p>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-dark-900 px-4 py-8 text-white">
      <div className="mx-auto max-w-6xl space-y-6">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-3xl font-bold">Meus celulares na nuvem</h1>
            <p className="text-dark-400">{me.customer.email} · provedor: {me.provider_mode}</p>
          </div>
          <div className="flex gap-2">
            <button onClick={() => refresh(token)} className="flex items-center gap-2 rounded-lg bg-dark-700 px-4 py-2"><RefreshCw className="h-4 w-4" />Atualizar</button>
            <button onClick={logout} className="flex items-center gap-2 rounded-lg bg-red-600/20 px-4 py-2 text-red-300"><LogOut className="h-4 w-4" />Sair</button>
          </div>
        </header>

        {me.simulated && <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-amber-200"><strong>Modo simulação:</strong> as tarefas são registradas e concluídas sem custo, mas nenhum Android real é acionado até contratar e vincular VMOS/redroid.</div>}
        {message && <p className="rounded-lg bg-green-500/15 p-3 text-green-300">{message}</p>}
        {error && <p className="rounded-lg bg-red-500/20 p-3 text-red-300">{error}</p>}

        <section className="rounded-2xl border border-dark-700 bg-dark-800 p-5">
          <h2 className="mb-3 text-xl font-semibold">Licença</h2>
          {me.licenses.length === 0 ? <p className="text-dark-400">Nenhuma licença ativada ainda.</p> : me.licenses.map((license) => (
            <p key={license.id}>{license.max_devices} aparelho(s) · {license.status} · {license.days_remaining} dia(s) restantes · {license.city_target}</p>
          ))}
          <div className="mt-4 flex flex-col gap-2 sm:flex-row">
            <input className={inputClass} placeholder="Ativar outra chave drp_..." value={licenseKey} onChange={(e) => setLicenseKey(e.target.value)} />
            <button disabled={busy || !licenseKey.trim()} onClick={activate} className="rounded-lg bg-primary-600 px-5 py-3 disabled:opacity-60">Ativar licença</button>
          </div>
        </section>

        <section className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {me.devices.map((device) => (
            <article key={device.id} className="rounded-2xl border border-dark-700 bg-dark-800 p-5">
              <Smartphone className="mb-3 h-8 w-8 text-primary-400" />
              <h3 className="font-semibold">Aparelho #{device.id}</h3>
              <p className="break-all text-sm text-dark-400">{device.instance_uid}</p>
              <dl className="mt-3 space-y-1 text-sm">
                <div>Status: <strong>{device.status}</strong></div>
                <div>Provedor: {device.provider || 'simulated'}{device.simulated ? ' (simulação)' : ''}</div>
                <div>Provisionamento: {device.provider_status || '-'}</div>
                <div>Proxy: {device.proxy_status || '-'}</div>
                <div>Cidade: {device.city_target}</div>
              </dl>
              <div className="mt-4 flex gap-2">
                <button disabled={busy} onClick={() => deviceAction(device.id, 'start')} className="flex items-center gap-1 rounded-lg bg-green-600 px-3 py-2"><Play className="h-4 w-4" />Iniciar</button>
                <button disabled={busy} onClick={() => deviceAction(device.id, 'stop')} className="flex items-center gap-1 rounded-lg bg-dark-600 px-3 py-2"><Square className="h-4 w-4" />Parar</button>
              </div>
            </article>
          ))}
        </section>

        <section className="rounded-2xl border border-dark-700 bg-dark-800 p-5">
          <h2 className="mb-4 text-xl font-semibold">Nova tarefa</h2>
          <form onSubmit={createTask} className="grid gap-4 md:grid-cols-2">
            <label>Aparelho
              <select className={inputClass} value={selectedDevice || ''} onChange={(e) => setSelectedDevice(Number(e.target.value))}>
                {me.devices.map((device) => <option key={device.id} value={device.id}>Aparelho #{device.id} — {device.status}</option>)}
              </select>
            </label>
            <label>Tarefa
              <select className={inputClass} value={taskType} onChange={(e) => setTaskType(e.target.value)}>
                <option value="tiktok_routine">Rotina TikTok (abrir + rolar)</option>
                <option value="open_app">Abrir aplicativo/TikTok</option>
                <option value="install_app">Instalar aplicativo</option>
                <option value="swipe">Rolar tela</option>
                <option value="tap">Tocar no centro da tela</option>
                <option value="wait">Esperar</option>
              </select>
            </label>
            {(taskType === 'install_app' || taskType === 'open_app') && <label>Pacote Android<input className={inputClass} value={packageName} onChange={(e) => setPackageName(e.target.value)} /></label>}
            {taskType === 'install_app' && <label>URL HTTPS do APK (obrigatória no provedor real)<input className={inputClass} placeholder="https://..." value={apkUrl} onChange={(e) => setApkUrl(e.target.value)} /></label>}
            {taskType === 'tiktok_routine' && <label>Quantidade de rolagens<input className={inputClass} type="number" min={1} max={100} value={repetitions} onChange={(e) => setRepetitions(Number(e.target.value))} /></label>}
            {taskType === 'wait' && <label>Segundos<input className={inputClass} type="number" min={0} max={3600} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} /></label>}
            <button disabled={busy || !selectedDevice} className="rounded-lg bg-primary-600 px-5 py-3 font-medium disabled:opacity-60 md:col-span-2">Enviar para a fila</button>
          </form>
        </section>

        <section className="rounded-2xl border border-dark-700 bg-dark-800 p-5">
          <h2 className="mb-4 text-xl font-semibold">Histórico de tarefas</h2>
          <div className="space-y-3">
            {tasks.length === 0 && <p className="text-dark-400">Nenhuma tarefa ainda.</p>}
            {tasks.map((task) => (
              <div key={task.id} className="rounded-lg bg-dark-700/60 p-3 text-sm">
                <strong>#{task.id} {task.task_type}</strong> · aparelho {task.device_id} · {task.status} · {task.provider}{task.simulated ? ' (simulação)' : ''}
                {task.result?.message && <p className="text-dark-300">{task.result.message}</p>}
                {task.error && <p className="text-red-300">{task.error}</p>}
              </div>
            ))}
          </div>
        </section>
      </div>
    </main>
  );
}
