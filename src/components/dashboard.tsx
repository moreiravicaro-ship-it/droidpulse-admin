'use client';

import { useEffect, useState } from 'react';
import {
  LayoutDashboard,
  Users,
  Smartphone,
  Play,
  Square,
  AlertTriangle,
  LogOut,
  RefreshCw,
  Plus,
  KeyRound,
  X,
  FlaskConical,
  ShoppingBag,
  CalendarPlus,
  Ban,
  ListTodo,
  LifeBuoy,
  ShieldCheck,
  Save,
  CheckCircle2,
} from 'lucide-react';
import { useAuth, type Device, type License } from '@/lib/auth';
import { StatsCards } from './stats-cards';
import { DevicesTable } from './devices-table';
import { ShiftsTable } from './shifts-table';
import { RevenueChart } from './revenue-chart';
import { LicenseModal } from './license-modal';
import { AdminOrders } from './admin-orders';
import { AdminSecurity } from './admin-security';
import { AdminCustomers, AdminSupport, AdminTasks } from './admin-people';
import Link from 'next/link';
import axios from 'axios';
import { API_URL } from '@/lib/api-url';
import {
  EmptyState,
  FarmCapacityCard,
  ProviderPill,
  RemoteScreenPlaceholder,
  StatusPill,
  providerLabel,
  statusLabel,
} from './farm-status';

type TabId = 'overview' | 'devices' | 'shifts' | 'licenses' | 'orders' | 'customers' | 'tasks' | 'support' | 'security';

const TABS: { id: TabId; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Visão geral', icon: LayoutDashboard },
  { id: 'devices', label: 'Aparelhos', icon: Smartphone },
  { id: 'shifts', label: 'Turnos', icon: Play },
  { id: 'licenses', label: 'Licenças', icon: Users },
  { id: 'orders', label: 'Pedidos', icon: ShoppingBag },
  { id: 'customers', label: 'Clientes', icon: Users },
  { id: 'tasks', label: 'Tarefas', icon: ListTodo },
  { id: 'support', label: 'Suporte', icon: LifeBuoy },
  { id: 'security', label: 'Segurança', icon: ShieldCheck },
];

export function Dashboard() {
  const {
    isAuthenticated,
    logout,
    refreshAll,
    stats,
    devices,
    shifts,
    licenses,
    startShift,
    stopShift,
    rotateProxy,
    deleteDevice,
    isLoading,
    error,
    adminToken,
  } = useAuth();
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [showLicenseModal, setShowLicenseModal] = useState(false);
  const [selectedDevice, setSelectedDevice] = useState<Device | null>(null);

  useEffect(() => {
    if (isAuthenticated) {
      refreshAll();
      // Polling curto: cadastros/pedidos/tarefas do portal refletem aqui.
      const timer = setInterval(() => refreshAll().catch(() => undefined), 10000);
      return () => clearInterval(timer);
    }
  }, [isAuthenticated, refreshAll]);

  if (!isAuthenticated) return null;

  const providerMode = stats?.provider_mode ?? devices[0]?.provider ?? 'simulated';
  const simulated = providerMode.toLowerCase() === 'simulated';
  const runningDevices = devices.filter((d) => d.status === 'running').length;

  return (
    <div className="dp-shell">
      <a
        href="#admin-main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-primary-600 focus:px-4 focus:py-2 focus:text-white"
      >
        Pular para o conteúdo
      </a>

      <header className="sticky top-0 z-40 border-b border-white/10 bg-dark-900/85 backdrop-blur">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="flex min-h-16 flex-wrap items-center justify-between gap-3 py-3">
            <div className="flex items-center gap-3">
              <span className="rounded-xl bg-primary-600/20 p-2 text-primary-300">
                <Smartphone aria-hidden="true" className="h-5 w-5" />
              </span>
              <div>
                <h1 className="text-lg font-bold leading-tight text-white">DroidMalha</h1>
                <p className="text-xs text-dark-400">Farm Android em casa · painel admin</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Link href="/planos" className="dp-btn-ghost">Planos</Link>
              <Link href="/cliente" className="dp-btn-ghost">Portal do cliente</Link>
              <ProviderPill provider={providerMode} />
              <button
                type="button"
                onClick={() => refreshAll()}
                disabled={isLoading}
                className="dp-btn-ghost"
                aria-label={isLoading ? 'Atualizando dados' : 'Atualizar dados'}
              >
                <RefreshCw aria-hidden="true" className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`} />
                <span className="hidden sm:inline">{isLoading ? 'Atualizando…' : 'Atualizar'}</span>
              </button>
              <button type="button" onClick={logout} className="dp-btn-danger">
                <LogOut aria-hidden="true" className="h-4 w-4" />
                Sair
              </button>
            </div>
          </div>
        </div>

        <nav aria-label="Seções do painel" className="border-t border-white/5">
          <div className="scrollbar-hide mx-auto max-w-7xl overflow-x-auto px-4 sm:px-6 lg:px-8">
            <ul className="flex min-w-max gap-1" role="tablist" aria-label="Abas do painel">
              {TABS.map((tab) => (
                <li key={tab.id} role="presentation">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === tab.id}
                    aria-controls={`${tab.id}-panel`}
                    id={`${tab.id}-tab`}
                    onClick={() => setActiveTab(tab.id)}
                    className={`flex items-center gap-2 border-b-2 px-4 py-3 text-sm font-medium transition-colors ${
                      activeTab === tab.id
                        ? 'border-primary-400 text-primary-300'
                        : 'border-transparent text-dark-400 hover:border-dark-500 hover:text-dark-100'
                    }`}
                  >
                    <tab.icon aria-hidden="true" className="h-4 w-4" />
                    {tab.label}
                    {tab.id === 'devices' && devices.length > 0 && (
                      <span className="rounded-full bg-dark-700 px-2 py-0.5 text-xs text-dark-200">{devices.length}</span>
                    )}
                    {tab.id === 'licenses' && licenses.length > 0 && (
                      <span className="rounded-full bg-dark-700 px-2 py-0.5 text-xs text-dark-200">{licenses.length}</span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </nav>
      </header>

      <main id="admin-main" className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
        <div aria-live="polite" className="space-y-4">
          {error && (
            <div role="alert" className="dp-alert-error">
              <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <p>
                  <strong>Não foi possível carregar tudo.</strong> {error}
                </p>
                <button type="button" onClick={() => refreshAll()} disabled={isLoading} className="dp-btn-ghost min-h-0 px-3 py-1.5">
                  <RefreshCw aria-hidden="true" className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`} />
                  Tentar de novo
                </button>
              </div>
            </div>
          )}

          {simulated && !error && (
            <div className="dp-alert-warning">
              <FlaskConical aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>
                <strong>Modo simulação ativo:</strong> licenças, aparelhos e tarefas são registrados, mas nenhum
                Android real é acionado. Para operar de verdade, vincule o provedor VMOS ou o redroid da farm local.
              </p>
            </div>
          )}
        </div>

        {activeTab === 'overview' && (
          <div id="overview-panel" role="tabpanel" aria-labelledby="overview-tab" className="mt-6 animate-fade-in space-y-6">
            <FarmCapacityCard
              providerMode={providerMode}
              runningDevices={stats?.running_devices ?? runningDevices}
              totalDevices={stats?.total_devices ?? devices.length}
              queuedTasks={stats?.queued_tasks}
            />
            <StatsCards stats={stats} isLoading={isLoading} />
            <div className="grid gap-6 lg:grid-cols-5">
              <div className="lg:col-span-2">
                <RevenueChart stats={stats} isLoading={isLoading} />
              </div>
              <div className="lg:col-span-3">
                <DevicesSummary
                  devices={devices}
                  isLoading={isLoading}
                  onStartShift={startShift}
                  onStopShift={stopShift}
                  onViewAll={() => setActiveTab('devices')}
                  onViewDetails={setSelectedDevice}
                />
              </div>
            </div>
          </div>
        )}

        {activeTab === 'devices' && (
          <div id="devices-panel" role="tabpanel" aria-labelledby="devices-tab" className="mt-6 animate-fade-in">
            <DevicesTable
              devices={devices}
              onStartShift={startShift}
              onStopShift={stopShift}
              onRotateProxy={rotateProxy}
              onViewDetails={setSelectedDevice}
              onDeleteDevice={deleteDevice}
              isLoading={isLoading}
            />
          </div>
        )}

        {activeTab === 'shifts' && (
          <div id="shifts-panel" role="tabpanel" aria-labelledby="shifts-tab" className="mt-6 animate-fade-in">
            <ShiftsTable shifts={shifts} devices={devices} isLoading={isLoading} />
          </div>
        )}

        {activeTab === 'orders' && (
          <div id="orders-panel" role="tabpanel" aria-labelledby="orders-tab" className="mt-6 animate-fade-in">
            <AdminOrders adminToken={adminToken} onChanged={() => refreshAll()} />
          </div>
        )}

        {activeTab === 'customers' && (
          <div id="customers-panel" role="tabpanel" aria-labelledby="customers-tab" className="mt-6 animate-fade-in">
            <AdminCustomers adminToken={adminToken} licenses={licenses} />
          </div>
        )}

        {activeTab === 'tasks' && (
          <div id="tasks-panel" role="tabpanel" aria-labelledby="tasks-tab" className="mt-6 animate-fade-in">
            <AdminTasks adminToken={adminToken} />
          </div>
        )}

        {activeTab === 'support' && (
          <div id="support-panel" role="tabpanel" aria-labelledby="support-tab" className="mt-6 animate-fade-in">
            <AdminSupport adminToken={adminToken} onOpenOrders={() => setActiveTab('orders')} />
          </div>
        )}

        {activeTab === 'security' && (
          <div id="security-panel" role="tabpanel" aria-labelledby="security-tab" className="mt-6 animate-fade-in">
            <AdminSecurity />
          </div>
        )}

        {activeTab === 'licenses' && (
          <div id="licenses-panel" role="tabpanel" aria-labelledby="licenses-tab" className="mt-6 animate-fade-in">
            <LicensesView
              licenses={licenses}
              isLoading={isLoading}
              adminToken={adminToken}
              onCreateLicense={() => setShowLicenseModal(true)}
              onChanged={() => refreshAll()}
            />
          </div>
        )}
      </main>

      {selectedDevice && (
        <DeviceDetailDialog device={selectedDevice} adminToken={adminToken} onClose={() => setSelectedDevice(null)} onChanged={() => refreshAll()} />
      )}

      {showLicenseModal && (
        <LicenseModal onClose={() => setShowLicenseModal(false)} onSuccess={() => setShowLicenseModal(false)} />
      )}
    </div>
  );
}

function DevicesSummary({
  devices,
  isLoading,
  onStartShift,
  onStopShift,
  onViewAll,
  onViewDetails,
}: {
  devices: Device[];
  isLoading?: boolean;
  onStartShift: (hours: number) => void;
  onStopShift: (reason: string) => void;
  onViewAll: () => void;
  onViewDetails: (device: Device) => void;
}) {
  const running = devices.filter((d) => d.status === 'running').length;
  const paused = devices.filter((d) => d.status === 'paused').length;
  const stopped = devices.filter((d) => ['stopped', 'error'].includes(d.status)).length;

  return (
    <section aria-labelledby="devices-summary-title" className="dp-card flex h-full flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 p-5">
        <div>
          <h2 id="devices-summary-title" className="text-base font-semibold text-white">
            Aparelhos recentes
          </h2>
          <p className="mt-0.5 text-sm text-dark-400">
            {running} rodando · {paused} pausado(s) · {stopped} parado(s)/erro
          </p>
        </div>
        {devices.length > 0 && (
          <button type="button" onClick={onViewAll} className="dp-btn-ghost min-h-0 px-3 py-2">
            Ver todos
          </button>
        )}
      </div>

      {isLoading && devices.length === 0 ? (
        <div aria-busy="true" className="space-y-3 p-5">
          <p role="status" aria-live="polite" className="sr-only">
            Carregando aparelhos…
          </p>
          {[...Array(3)].map((_, i) => (
            <div key={i} aria-hidden="true" className="h-14 animate-pulse rounded-xl bg-dark-700/70" />
          ))}
        </div>
      ) : devices.length === 0 ? (
        <EmptyState
          icon={Smartphone}
          title="Nenhum aparelho ainda"
          description="Crie uma licença para provisionar os primeiros aparelhos da farm."
        />
      ) : (
        <ul className="divide-y divide-white/5">
          {devices.slice(0, 5).map((device) => (
            <li key={device.id} className="flex flex-wrap items-center justify-between gap-3 p-4 transition-colors hover:bg-dark-700/40 sm:px-5">
              <div className="flex min-w-0 items-center gap-3">
                <span className="rounded-lg bg-primary-500/10 p-2 text-primary-300">
                  <Smartphone aria-hidden="true" className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <button
                    type="button"
                    onClick={() => onViewDetails(device)}
                    className="block max-w-full truncate text-left font-mono text-sm font-medium text-white underline-offset-4 hover:underline"
                    aria-label={`Ver detalhes de ${device.instance_uid}`}
                  >
                    {device.instance_uid}
                  </button>
                  <p className="mt-0.5 text-xs text-dark-400">
                    {device.city_target} · {providerLabel(device.provider)}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusPill status={device.status} pulse={device.status === 'running'} />
                {device.status === 'running' ? (
                  <button
                    type="button"
                    onClick={() => onStopShift('manual')}
                    className="dp-btn-danger min-h-0 px-3 py-2"
                    aria-label={`Parar turno de ${device.instance_uid}`}
                  >
                    <Square aria-hidden="true" className="h-4 w-4" />
                    Parar
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onStartShift(8)}
                    className="dp-btn-success min-h-0 px-3 py-2"
                    aria-label={`Iniciar turno de 8 horas em ${device.instance_uid}`}
                  >
                    <Play aria-hidden="true" className="h-4 w-4" />
                    Iniciar
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function LicensesView({
  licenses,
  isLoading,
  adminToken,
  onCreateLicense,
  onChanged,
}: {
  licenses: License[];
  isLoading?: boolean;
  adminToken: string | null;
  onCreateLicense: () => void;
  onChanged?: () => void;
}) {
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function licenseAction(license: License, action: 'renew' | 'suspend' | 'reactivate') {
    const labels = { renew: 'renovar por +30 dias', suspend: 'suspender', reactivate: 'reativar' } as const;
    if (!confirm(`Confirma ${labels[action]} a licença de ${license.client_email}?`)) return;
    setBusyAction(`${action}-${license.id}`);
    setActionMessage(null);
    setActionError(null);
    try {
      const client = axios.create({
        baseURL: API_URL,
        timeout: 30000,
        headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
      });
      await client.post(
        `/admin/licenses/${license.id}/${action}`,
        action === 'renew' ? { days_valid: 30 } : undefined,
      );
      setActionMessage(`Licença de ${license.client_email}: ação “${labels[action]}” registrada.`);
      onChanged?.();
    } catch (err: any) {
      setActionError(
        [404, 405, 501].includes(err?.response?.status)
          ? `A ação “${labels[action]}” ainda não está disponível na API neste ambiente.`
          : err?.response?.data?.detail || 'Não foi possível concluir a ação na licença.',
      );
    } finally {
      setBusyAction(null);
    }
  }

  function licenseActions(license: License) {
    const suspended = license.status === 'suspended';
    return (
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busyAction !== null}
          onClick={() => licenseAction(license, 'renew')}
          className="dp-btn-ghost min-h-0 px-3 py-2"
          aria-label={`Renovar licença de ${license.client_email} por 30 dias`}
        >
          <CalendarPlus aria-hidden="true" className="h-4 w-4" />
          Renovar +30d
        </button>
        {suspended ? (
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => licenseAction(license, 'reactivate')}
            className="dp-btn-success min-h-0 px-3 py-2"
            aria-label={`Reativar licença de ${license.client_email}`}
          >
            <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
            Reativar
          </button>
        ) : (
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => licenseAction(license, 'suspend')}
            className="dp-btn-danger min-h-0 px-3 py-2"
            aria-label={`Suspender licença de ${license.client_email}`}
          >
            <Ban aria-hidden="true" className="h-4 w-4" />
            Suspender
          </button>
        )}
      </div>
    );
  }
  return (
    <section aria-labelledby="licenses-title" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="licenses-title" className="text-xl font-semibold text-white">
            Licenças
          </h2>
          <p className="mt-0.5 text-sm text-dark-400">
            Cada licença provisiona aparelhos para um cliente. Lembre da capacidade estimada da farm ao vender planos grandes.
          </p>
        </div>
        <button type="button" onClick={onCreateLicense} className="dp-btn-primary">
          <Plus aria-hidden="true" className="h-4 w-4" />
          Nova licença
        </button>
      </div>

      <div aria-live="polite" className="space-y-3">
        {actionMessage && (
          <div role="status" className="dp-alert-success">
            <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{actionMessage}</p>
          </div>
        )}
        {actionError && (
          <div role="alert" className="dp-alert-error">
            <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{actionError}</p>
          </div>
        )}
      </div>

      <div className="dp-card overflow-hidden">
        {isLoading && licenses.length === 0 ? (
          <div aria-busy="true" className="space-y-3 p-5">
            <p role="status" aria-live="polite" className="sr-only">
              Carregando licenças…
            </p>
            {[...Array(3)].map((_, i) => (
              <div key={i} aria-hidden="true" className="h-14 animate-pulse rounded-xl bg-dark-700/70" />
            ))}
          </div>
        ) : licenses.length === 0 ? (
          <EmptyState
            icon={KeyRound}
            title="Nenhuma licença criada ainda"
            description="Crie a primeira licença para provisionar aparelhos e liberar o acesso do cliente no portal."
            action={
              <button type="button" onClick={onCreateLicense} className="dp-btn-primary">
                <Plus aria-hidden="true" className="h-4 w-4" />
                Criar primeira licença
              </button>
            }
          />
        ) : (
          <>
            {/* Cartões no celular */}
            <ul className="divide-y divide-white/5 md:hidden">
              {licenses.map((license) => (
                <li key={license.id} className="space-y-2 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="break-all font-medium text-white">{license.client_email}</p>
                    <StatusPill status={license.status} />
                  </div>
                  <p className="break-all font-mono text-xs text-dark-300">{license.license_key}</p>
                  <p className="text-sm text-dark-400">
                    {license.active_devices_count ?? 0}/{license.max_devices} aparelho(s) em uso · expira em{' '}
                    {license.expires_at ? new Date(license.expires_at).toLocaleDateString('pt-BR') : '—'}
                  </p>
                  {licenseActions(license)}
                </li>
              ))}
            </ul>

            {/* Tabela em telas maiores */}
            <div className="hidden overflow-x-auto md:block" role="region" aria-label="Tabela de licenças" tabIndex={0}>
              <table className="w-full min-w-[760px] text-sm">
                <caption className="sr-only">Licenças criadas, com cliente, chave, status e expiração</caption>
                <thead>
                  <tr className="border-b border-white/10 bg-dark-700/40 text-left text-xs font-semibold uppercase tracking-wider text-dark-300">
                    <th scope="col" className="px-4 py-3">Cliente</th>
                    <th scope="col" className="px-4 py-3">Chave</th>
                    <th scope="col" className="px-4 py-3">Status</th>
                    <th scope="col" className="px-4 py-3">Aparelhos em uso</th>
                    <th scope="col" className="px-4 py-3">Expiração</th>
                    <th scope="col" className="px-4 py-3">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {licenses.map((license) => (
                    <tr key={license.id} className="transition-colors hover:bg-dark-700/40">
                      <td className="break-all px-4 py-3.5 text-white">{license.client_email}</td>
                      <td className="break-all px-4 py-3.5 font-mono text-dark-300">{license.license_key}</td>
                      <td className="px-4 py-3.5">
                        <StatusPill status={license.status} />
                      </td>
                      <td className="px-4 py-3.5 text-dark-200">
                        {license.active_devices_count ?? 0}/{license.max_devices}
                      </td>
                      <td className="px-4 py-3.5 text-dark-200">
                        {license.expires_at ? new Date(license.expires_at).toLocaleDateString('pt-BR') : '—'}
                      </td>
                      <td className="px-4 py-3.5">{licenseActions(license)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function DeviceDetailDialog({
  device,
  adminToken,
  onClose,
  onChanged,
}: {
  device: Device;
  adminToken: string | null;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const [form, setForm] = useState({
    provider: device.provider ?? 'simulated',
    external_device_id: device.external_device_id ?? '',
    provider_status: device.provider_status ?? 'not_provisioned',
    proxy_protocol: device.proxy_protocol ?? '',
    proxy_host: device.proxy_host ?? '',
    proxy_port: device.proxy_port ? String(device.proxy_port) : '',
    proxy_username: device.proxy_username ?? '',
    proxy_password: '',
    proxy_status: device.proxy_status ?? 'not_configured',
  });
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  async function saveAssignment(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaveMessage(null);
    setSaveError(null);
    try {
      const client = axios.create({
        baseURL: API_URL,
        timeout: 30000,
        headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
      });
      await client.patch(`/admin/devices/${device.id}/assign`, {
        provider: form.provider,
        external_device_id: form.external_device_id.trim() || null,
        provider_status: form.provider_status,
        proxy_protocol: form.proxy_protocol.trim() || null,
        proxy_host: form.proxy_host.trim() || null,
        proxy_port: form.proxy_port ? Number(form.proxy_port) : null,
        proxy_username: form.proxy_username.trim() || null,
        proxy_password: form.proxy_password || null,
        proxy_status: form.proxy_status,
      });
      setForm((current) => ({ ...current, proxy_password: '' }));
      setSaveMessage('Aparelho atualizado. O cliente vê provedor/proxy/status no próximo refresh (polling de 5s).');
      onChanged?.();
    } catch (err: any) {
      setSaveError(
        [404, 405, 501].includes(err?.response?.status)
          ? 'A edição de aparelho ainda não está disponível na API neste ambiente.'
          : err?.response?.data?.detail || 'Não foi possível salvar o aparelho.',
      );
    } finally {
      setSaving(false);
    }
  }
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const simulated = device.simulated ?? (device.provider ?? 'simulated').toLowerCase() === 'simulated';

  const rows: [string, string][] = [
    ['Status', statusLabel(device.status)],
    ['Provedor', providerLabel(device.provider)],
    ['Provisionamento', statusLabel(device.provider_status)],
    ['Cidade alvo', device.city_target],
    ['Proxy', `${statusLabel(device.proxy_status)}${device.current_proxy_city ? ` · ${device.current_proxy_city}` : ''}${device.current_proxy_ip ? ` · ${device.current_proxy_ip}` : ''}`],
    ['Porta ADB', String(device.adb_port)],
    ['Horas de turno', `${(device.total_shift_hours ?? 0).toFixed(1)}h`],
    ['Dados', `${(device.total_data_mb ?? 0).toFixed(1)} MB`],
    ['Atualizações de GPS', String(device.total_gps_updates ?? 0)],
    [
      'Último sinal',
      device.last_heartbeat ? new Date(device.last_heartbeat).toLocaleString('pt-BR') : 'Nunca',
    ],
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-0 backdrop-blur-sm sm:items-center sm:p-4" role="presentation" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="device-detail-title"
        className="dp-card max-h-[92vh] w-full max-w-2xl animate-slide-up overflow-y-auto rounded-b-none p-5 sm:rounded-b-2xl sm:p-6"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="device-detail-title" className="break-all font-mono text-lg font-bold text-white">
              {device.instance_uid}
            </h2>
            <div className="mt-2 flex flex-wrap gap-2">
              <StatusPill status={device.status} pulse={device.status === 'running'} />
              <ProviderPill provider={device.provider} />
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            autoFocus
            aria-label="Fechar detalhes do aparelho"
            className="rounded-lg p-2 text-dark-300 transition-colors hover:bg-dark-700 hover:text-white"
          >
            <X aria-hidden="true" className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 grid gap-5 sm:grid-cols-[220px_1fr]">
          <RemoteScreenPlaceholder simulated={simulated} />
          <dl className="grid grid-cols-1 gap-x-4 gap-y-3 text-sm min-[420px]:grid-cols-2">
            {rows.map(([label, value]) => (
              <div key={label} className="rounded-xl bg-dark-700/50 p-3 ring-1 ring-inset ring-white/5">
                <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">{label}</dt>
                <dd className="mt-1 break-words font-medium text-dark-100">{value}</dd>
              </div>
            ))}
          </dl>
        </div>

        <form onSubmit={saveAssignment} className="mt-6 border-t border-white/10 pt-5" aria-busy={saving}>
          <h3 className="font-semibold text-white">Editar provedor e proxy</h3>
          <p className="mt-1 text-sm text-dark-400">
            Vincula este aparelho ao provedor real (VMOS/redroid) e ao proxy. A senha do proxy nunca é exibida;
            deixe em branco para manter a atual.
          </p>
          <div aria-live="polite" className="mt-3 space-y-3">
            {saveMessage && (
              <div role="status" className="dp-alert-success">
                <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
                <p>{saveMessage}</p>
              </div>
            )}
            {saveError && (
              <div role="alert" className="dp-alert-error">
                <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
                <p>{saveError}</p>
              </div>
            )}
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="device-provider" className="dp-label">Provedor</label>
              <select id="device-provider" className="dp-input" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })} disabled={saving}>
                <option value="simulated">Simulado (sem aparelho real)</option>
                <option value="vmos">VMOS</option>
                <option value="redroid">redroid (farm local)</option>
              </select>
            </div>
            <div>
              <label htmlFor="device-external-id" className="dp-label">ID externo do aparelho</label>
              <input id="device-external-id" className="dp-input font-mono" value={form.external_device_id} onChange={(e) => setForm({ ...form, external_device_id: e.target.value })} placeholder="ID no VMOS/redroid" disabled={saving} />
            </div>
            <div>
              <label htmlFor="device-provider-status" className="dp-label">Status de provisionamento</label>
              <select id="device-provider-status" className="dp-input" value={form.provider_status} onChange={(e) => setForm({ ...form, provider_status: e.target.value })} disabled={saving}>
                <option value="not_provisioned">Não provisionado</option>
                <option value="provisioned">Provisionado</option>
                <option value="simulated">Simulação</option>
              </select>
            </div>
            <div>
              <label htmlFor="device-proxy-status" className="dp-label">Status do proxy</label>
              <select id="device-proxy-status" className="dp-input" value={form.proxy_status} onChange={(e) => setForm({ ...form, proxy_status: e.target.value })} disabled={saving}>
                <option value="not_configured">Não configurado</option>
                <option value="configured">Configurado</option>
                <option value="simulated">Simulação</option>
              </select>
            </div>
            <div>
              <label htmlFor="device-proxy-protocol" className="dp-label">Protocolo do proxy</label>
              <input id="device-proxy-protocol" className="dp-input" value={form.proxy_protocol} onChange={(e) => setForm({ ...form, proxy_protocol: e.target.value })} placeholder="socks5 / http" disabled={saving} />
            </div>
            <div>
              <label htmlFor="device-proxy-host" className="dp-label">Host do proxy</label>
              <input id="device-proxy-host" className="dp-input font-mono" value={form.proxy_host} onChange={(e) => setForm({ ...form, proxy_host: e.target.value })} placeholder="host ou IP" disabled={saving} />
            </div>
            <div>
              <label htmlFor="device-proxy-port" className="dp-label">Porta do proxy</label>
              <input id="device-proxy-port" className="dp-input" type="number" min={1} max={65535} value={form.proxy_port} onChange={(e) => setForm({ ...form, proxy_port: e.target.value })} disabled={saving} />
            </div>
            <div>
              <label htmlFor="device-proxy-username" className="dp-label">Usuário do proxy</label>
              <input id="device-proxy-username" className="dp-input" value={form.proxy_username} onChange={(e) => setForm({ ...form, proxy_username: e.target.value })} autoComplete="off" disabled={saving} />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="device-proxy-password" className="dp-label">Senha do proxy (só para trocar)</label>
              <input id="device-proxy-password" className="dp-input" type="password" value={form.proxy_password} onChange={(e) => setForm({ ...form, proxy_password: e.target.value })} placeholder="Deixe em branco para manter a atual" autoComplete="new-password" disabled={saving} />
            </div>
          </div>
          <button type="submit" disabled={saving} className="dp-btn-primary mt-5">
            <Save aria-hidden="true" className="h-4 w-4" />
            {saving ? 'Salvando…' : 'Salvar provedor/proxy'}
          </button>
        </form>
      </div>
    </div>
  );
}
