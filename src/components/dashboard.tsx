'use client';

import { useEffect, useState } from 'react';
import { LayoutDashboard, Users, Smartphone, Play, Pause, TrendingUp, AlertTriangle, Settings, LogOut, RefreshCw } from 'lucide-react';
import { useAuth } from '@/lib/auth';
import { StatsCards } from './stats-cards';
import { DevicesTable } from './devices-table';
import { ShiftsTable } from './shifts-table';
import { RevenueChart } from './revenue-chart';
import { LicenseModal } from './license-modal';

export function Dashboard() {
  const { isAuthenticated, logout, refreshAll, stats, devices, shifts, licenses, startShift, stopShift, rotateProxy, deleteDevice, isLoading, error } = useAuth();
  const [activeTab, setActiveTab] = useState<'overview' | 'devices' | 'shifts' | 'licenses'>('overview');
  const [showLicenseModal, setShowLicenseModal] = useState(false);

  useEffect(() => {
    if (isAuthenticated) {
      refreshAll();
    }
  }, [isAuthenticated, refreshAll]);

  const handleRefresh = () => {
    refreshAll();
  };

  if (!isAuthenticated) return null;

  return (
    <div className="min-h-screen bg-dark-900">
      {/* Header */}
      <header className="bg-dark-800 border-b border-dark-700 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            <div className="flex items-center gap-4">
              <button
                onClick={handleRefresh}
                disabled={isLoading}
                className="p-2 rounded-lg bg-dark-700 hover:bg-dark-600 text-dark-300 hover:text-white transition-colors"
                title="Atualizar dados"
              >
                <RefreshCw className={`h-5 w-5 ${isLoading ? 'animate-spin' : ''}`} />
              </button>
              <h1 className="text-xl font-bold text-white">DroidPulse Cloud Admin</h1>
            </div>

            <div className="flex items-center gap-4">
              <span className="text-sm text-dark-400 hidden sm:block">
                {stats && `Receita estimada: R$ ${stats.revenue_estimate_monthly.toLocaleString('pt-BR')}/mês`}
              </span>
              <button
                onClick={logout}
                className="flex items-center gap-2 px-3 py-2 rounded-lg bg-red-600/20 hover:bg-red-600/30 text-red-400 hover:text-red-300 text-sm font-medium transition-colors"
              >
                <LogOut className="h-4 w-4" />
                Sair
              </button>
            </div>
          </div>
        </div>

        {/* Tabs */}
        <nav className="border-t border-dark-700" aria-label="Navegação principal">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <ul className="flex flex-wrap -mb-px gap-1" role="tablist">
              {[
                { id: 'overview', label: 'Visão Geral', icon: LayoutDashboard },
                { id: 'devices', label: 'Dispositivos', icon: Smartphone },
                { id: 'shifts', label: 'Turnos', icon: Play },
                { id: 'licenses', label: 'Licenças', icon: Users },
              ].map((tab) => (
                <li key={tab.id} role="presentation">
                  <button
                    role="tab"
                    aria-selected={activeTab === tab.id}
                    aria-controls={`${tab.id}-panel`}
                    id={`${tab.id}-tab`}
                    onClick={() => setActiveTab(tab.id as typeof activeTab)}
                    className={`flex items-center gap-2 px-4 py-3 rounded-t-lg text-sm font-medium transition-colors ${
                      activeTab === tab.id
                        ? 'bg-dark-900 text-primary-400 border-b-2 border-primary-500'
                        : 'text-dark-400 hover:text-dark-200 hover:bg-dark-800'
                    }`}
                  >
                    <tab.icon className="h-4 w-4" />
                    {tab.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </nav>
      </header>

      {/* Content */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {error && (
          <div className="mb-6 flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-300">
            <AlertTriangle className="h-5 w-5 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}
        {activeTab === 'overview' && (
          <div id="overview-panel" role="tabpanel" aria-labelledby="overview-tab" className="animate-fade-in">
            <StatsCards stats={stats} />
            <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3 mt-6">
              <RevenueChart stats={stats} />
              <div className="md:col-span-2">
                <DevicesSummary devices={devices} onStartShift={startShift} onStopShift={stopShift} />
              </div>
            </div>
          </div>
        )}

        {activeTab === 'devices' && (
          <div id="devices-panel" role="tabpanel" aria-labelledby="devices-tab" className="animate-fade-in">
            <DevicesTable
              devices={devices}
              onStartShift={startShift}
              onStopShift={stopShift}
              onRotateProxy={rotateProxy}
              onViewDetails={(device) => alert(`${device.instance_uid}\nCidade: ${device.city_target}\nStatus: ${device.status}\nProxy: ${device.current_proxy_ip || 'N/A'}`)}
              onDeleteDevice={deleteDevice}
              isLoading={isLoading}
            />
          </div>
        )}

        {activeTab === 'shifts' && (
          <div id="shifts-panel" role="tabpanel" aria-labelledby="shifts-tab" className="animate-fade-in">
            <ShiftsTable shifts={shifts} devices={devices} isLoading={isLoading} />
          </div>
        )}

        {activeTab === 'licenses' && (
          <div id="licenses-panel" role="tabpanel" aria-labelledby="licenses-tab" className="animate-fade-in">
            <LicensesView licenses={licenses} onCreateLicense={() => setShowLicenseModal(true)} />
          </div>
        )}
      </main>

      {/* Modals */}
      {showLicenseModal && (
        <LicenseModal
          onClose={() => setShowLicenseModal(false)}
          onSuccess={() => setShowLicenseModal(false)}
        />
      )}
    </div>
  );
}

// Sub-componentes
function DevicesSummary({ devices, onStartShift, onStopShift }: { devices: any[], onStartShift: any, onStopShift: any }) {
  const running = devices.filter(d => d.status === 'running').length;
  const paused = devices.filter(d => d.status === 'paused').length;
  const stopped = devices.filter(d => ['stopped', 'error'].includes(d.status)).length;

  return (
    <div className="bg-dark-800 rounded-xl border border-dark-700 overflow-hidden">
      <div className="p-4 border-b border-dark-700 flex items-center justify-between">
        <h2 className="text-lg font-semibold">Dispositivos Recentes</h2>
        <div className="flex items-center gap-4 text-sm">
          <span className="flex items-center gap-1 text-green-400"><span className="w-2 h-2 rounded-full bg-green-400" /> {running} Ativos</span>
          <span className="flex items-center gap-1 text-yellow-400"><span className="w-2 h-2 rounded-full bg-yellow-400" /> {paused} Pausados</span>
          <span className="flex items-center gap-1 text-dark-400"><span className="w-2 h-2 rounded-full bg-dark-500" /> {stopped} Parados</span>
        </div>
      </div>
      <div className="divide-y divide-dark-700">
        {devices.slice(0, 5).map((device) => (
          <div key={device.id} className="p-4 flex items-center justify-between hover:bg-dark-700/50">
            <div className="flex items-center gap-4">
              <span className={`w-3 h-3 rounded-full ${device.status === 'running' ? 'bg-green-400' : device.status === 'paused' ? 'bg-yellow-400' : 'bg-dark-500'}`} />
              <div>
                <p className="font-medium">{device.instance_uid}</p>
                <p className="text-sm text-dark-400">{device.city_target} • {device.status}</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {device.status === 'running' ? (
                <button onClick={() => onStopShift('manual')} className="px-3 py-1 text-xs bg-red-600/20 text-red-400 hover:bg-red-600/30 rounded">Parar</button>
              ) : (
                <button onClick={() => onStartShift(8)} className="px-3 py-1 text-xs bg-green-600/20 text-green-400 hover:bg-green-600/30 rounded">Iniciar</button>
              )}
            </div>
          </div>
        ))}
        {devices.length === 0 && (
          <div className="p-8 text-center text-dark-400">
            Nenhum dispositivo configurado
          </div>
        )}
      </div>
    </div>
  );
}

function LicensesView({ licenses, onCreateLicense }: { licenses: any[]; onCreateLicense: () => void }) {
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Licenças</h2>
        <button onClick={onCreateLicense} className="px-4 py-2 bg-primary-600 hover:bg-primary-700 rounded-lg text-sm font-medium">
          <Users className="h-4 w-4 inline mr-2" /> Nova Licença
        </button>
      </div>
      <div className="bg-dark-800 rounded-xl border border-dark-700 overflow-x-auto">
        {licenses.length === 0 ? (
          <div className="p-8 text-center text-dark-400">Nenhuma licença encontrada no backend</div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-dark-700 text-left text-dark-400">
                <th className="px-4 py-3">Cliente</th>
                <th className="px-4 py-3">Chave</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Dispositivos</th>
                <th className="px-4 py-3">Expiração</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-dark-700">
              {licenses.map((license) => (
                <tr key={license.id} className="hover:bg-dark-700/50">
                  <td className="px-4 py-3">{license.client_email}</td>
                  <td className="px-4 py-3 font-mono text-dark-300">{license.license_key}</td>
                  <td className="px-4 py-3">{license.status}</td>
                  <td className="px-4 py-3">{license.active_devices_count ?? 0}/{license.max_devices}</td>
                  <td className="px-4 py-3">{license.expires_at ? new Date(license.expires_at).toLocaleDateString('pt-BR') : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function SkeletonCard() {
  return (
    <div className="bg-dark-800 rounded-xl p-6 border border-dark-700 animate-pulse">
      <div className="h-4 bg-dark-700 rounded w-3/4 mb-4" />
      <div className="h-8 bg-dark-700 rounded w-1/2" />
    </div>
  );
}