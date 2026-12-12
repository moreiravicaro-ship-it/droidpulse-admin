'use client';

import { useState } from 'react';
import { Smartphone, Play, Pause, RotateCw, MapPin, Wifi, Trash2, Eye, MoreHorizontal, ChevronDown, ChevronUp } from 'lucide-react';
import { Device } from '@/lib/auth';

interface DevicesTableProps {
  devices: Device[];
  onStartShift: (hours: number) => void;
  onStopShift: (reason: string) => void;
  onRotateProxy: (deviceId: number) => void;
  onViewDetails: (device: Device) => void;
  onDeleteDevice: (deviceId: number) => void;
  isLoading?: boolean;
}

export function DevicesTable({
  devices,
  onStartShift,
  onStopShift,
  onRotateProxy,
  onViewDetails,
  onDeleteDevice,
  isLoading,
}: DevicesTableProps) {
  const [sortConfig, setSortConfig] = useState<{ key: string; direction: 'asc' | 'desc' }>({ key: 'created_at', direction: 'desc' });
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedRow, setExpandedRow] = useState<number | null>(null);

  const sortedDevices = [...devices].sort((a, b) => {
    const aVal = a[sortConfig.key as keyof Device];
    const bVal = b[sortConfig.key as keyof Device];
    if (aVal < bVal) return sortConfig.direction === 'asc' ? -1 : 1;
    if (aVal > bVal) return sortConfig.direction === 'asc' ? 1 : -1;
    return 0;
  });

  const filteredDevices = sortedDevices.filter(device => {
    const matchesStatus = filterStatus === 'all' || device.status === filterStatus;
    const matchesSearch = device.instance_uid.toLowerCase().includes(searchQuery.toLowerCase()) ||
      device.city_target.toLowerCase().includes(searchQuery.toLowerCase());
    return matchesStatus && matchesSearch;
  });

  const statuses = ['all', 'running', 'paused', 'stopped', 'starting', 'stopping', 'error', 'creating'];

  if (isLoading) {
    return <TableSkeleton />;
  }

  return (
    <div className="bg-dark-800 rounded-xl border border-dark-700 overflow-hidden">
      {/* Toolbar */}
      <div className="p-4 border-b border-dark-700 flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
        <div className="flex flex-col sm:flex-row gap-3 w-full sm:w-auto">
          <div className="relative">
            <input
              type="text"
              placeholder="Buscar por UID ou cidade..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full sm:w-64 px-4 py-2 bg-dark-700 border border-dark-600 rounded-lg text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
            <Search className="absolute right-3 top-1/2 -translate-y-1/2 text-dark-400 h-4 w-4" />
          </div>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="px-4 py-2 bg-dark-700 border border-dark-600 rounded-lg text-white focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
          >
            {statuses.map(s => (
              <option key={s} value={s}>{s === 'all' ? 'Todos os status' : s.charAt(0).toUpperCase() + s.slice(1)}</option>
            ))}
          </select>
        </div>
        <div className="text-sm text-dark-400">
          {filteredDevices.length} de {devices.length} dispositivos
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full" role="table">
          <thead>
            <tr className="bg-dark-700/50 border-b border-dark-700">
              {[
                { key: 'instance_uid', label: 'Dispositivo' },
                { key: 'city_target', label: 'Cidade' },
                { key: 'status', label: 'Status' },
                { key: 'adb_port', label: 'Porta ADB' },
                { key: 'current_proxy_city', label: 'Proxy' },
                { key: 'total_shift_hours', label: 'Horas Turno' },
                { key: 'total_data_mb', label: 'Dados (MB)' },
                { key: 'total_gps_updates', label: 'GPS Updates' },
                { key: 'last_heartbeat', label: 'Último Heartbeat' },
                { key: 'actions', label: 'Ações', sortable: false },
              ].map((col) => (
                <th
                  key={col.key}
                  className={`px-4 py-3 text-left text-xs font-semibold text-dark-300 uppercase tracking-wider cursor-pointer hover:text-white ${col.sortable !== false ? 'select-none' : ''}`}
                  onClick={() => col.sortable !== false && handleSort(col.key)}
                >
                  <div className="flex items-center gap-1">
                    {col.label}
                    {col.sortable !== false && sortConfig.key === col.key && (
                      sortConfig.direction === 'asc' ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />
                    )}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-dark-700">
            {filteredDevices.length === 0 ? (
              <tr>
                <td colSpan={10} className="px-4 py-12 text-center text-dark-400">
                  {devices.length === 0 ? 'Nenhum dispositivo configurado' : 'Nenhum dispositivo encontrado com os filtros atuais'}
                </td>
              </tr>
            ) : (
              filteredDevices.map((device) => (
                <tr
                  key={device.id}
                  className={`hover:bg-dark-700/50 transition-colors ${expandedRow === device.id ? 'bg-dark-700/30' : ''}`}
                >
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-3">
                      <Smartphone className="h-5 w-5 text-dark-400" />
                      <div>
                        <p className="font-mono text-sm font-medium">{device.instance_uid}</p>
                        <p className="text-xs text-dark-400">ID: {device.id}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-2">
                      <MapPin className="h-4 w-4 text-dark-400" />
                      <span className="text-sm">{device.city_target}</span>
                    </div>
                  </td>
                  <td className="px-4 py-4">
                    <StatusBadge status={device.status} />
                  </td>
                  <td className="px-4 py-4 text-sm font-mono text-dark-300">{device.adb_port}</td>
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-2">
                      <Wifi className="h-4 w-4 text-dark-400" />
                      <span className="text-sm text-dark-300">{device.current_proxy_city || 'N/A'}</span>
                      {device.current_proxy_ip && (
                        <span className="text-xs text-dark-400 font-mono">{device.current_proxy_ip}</span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-4 text-sm text-dark-300">{device.total_shift_hours.toFixed(1)}h</td>
                  <td className="px-4 py-4 text-sm text-dark-300">{device.total_data_mb.toFixed(1)}</td>
                  <td className="px-4 py-4 text-sm text-dark-300">{device.total_gps_updates}</td>
                  <td className="px-4 py-4 text-sm text-dark-400">
                    {device.last_heartbeat ? formatRelativeTime(device.last_heartbeat) : 'Nunca'}
                  </td>
                  <td className="px-4 py-4">
                    <DeviceActions
                      device={device}
                      onStartShift={onStartShift}
                      onStopShift={onStopShift}
                      onRotateProxy={onRotateProxy}
                      onViewDetails={onViewDetails}
                      onDeleteDevice={onDeleteDevice}
                    />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      <div className="p-4 border-t border-dark-700 flex items-center justify-between">
        <p className="text-sm text-dark-400">
          Mostrando {filteredDevices.length} dispositivos
        </p>
      </div>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const configs: Record<string, { label: string; className: string; icon: React.ComponentType<{ className?: string }> }> = {
    running: { label: 'Rodando', className: 'bg-green-500/20 text-green-400', icon: Play },
    paused: { label: 'Pausado', className: 'bg-yellow-500/20 text-yellow-400', icon: Pause },
    stopped: { label: 'Parado', className: 'bg-dark-500 text-dark-300', icon: Smartphone },
    starting: { label: 'Iniciando', className: 'bg-blue-500/20 text-blue-400', icon: RotateCw },
    stopping: { label: 'Parando', className: 'bg-orange-500/20 text-orange-400', icon: RotateCw },
    error: { label: 'Erro', className: 'bg-red-500/20 text-red-400', icon: AlertTriangle },
    creating: { label: 'Criando', className: 'bg-purple-500/20 text-purple-400', icon: RotateCw },
  };

  const config = configs[status] || { label: status, className: 'bg-dark-500 text-dark-300', icon: Smartphone };
  const Icon = config.icon;

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${config.className}`}>
      <Icon className="h-3 w-3" />
      {config.label}
    </span>
  );
}

function DeviceActions({
  device,
  onStartShift,
  onStopShift,
  onRotateProxy,
  onViewDetails,
  onDeleteDevice,
}: {
  device: Device;
  onStartShift: (hours: number) => void;
  onStopShift: (reason: string) => void;
  onRotateProxy: (deviceId: number) => void;
  onViewDetails: (device: Device) => void;
  onDeleteDevice: (deviceId: number) => void;
}) {
  const [showDropdown, setShowDropdown] = useState(false);

  return (
    <div className="relative">
      <button
        onClick={() => setShowDropdown(!showDropdown)}
        className="p-2 rounded-lg hover:bg-dark-700 text-dark-400 hover:text-white transition-colors"
        aria-label="Mais ações"
      >
        <MoreHorizontal className="h-4 w-4" />
      </button>

      {showDropdown && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setShowDropdown(false)} />
          <div className="absolute right-0 top-full z-20 mt-1 w-44 bg-dark-800 rounded-lg border border-dark-700 shadow-lg py-1 animate-fade-in">
            {device.status === 'running' || device.status === 'paused' ? (
              <>
                <button
                  onClick={() => { onStopShift('manual'); setShowDropdown(false); }}
                  className="w-full px-4 py-2 text-left text-sm text-red-400 hover:bg-dark-700 flex items-center gap-2"
                >
                  <Pause className="h-4 w-4" /> Parar Turno
                </button>
                <button
                  onClick={() => { onRotateProxy(device.id); setShowDropdown(false); }}
                  className="w-full px-4 py-2 text-left text-sm text-blue-400 hover:bg-dark-700 flex items-center gap-2"
                >
                  <RotateCw className="h-4 w-4" /> Rotacionar Proxy
                </button>
              </>
            ) : (
              <button
                onClick={() => { onStartShift(8); setShowDropdown(false); }}
                className="w-full px-4 py-2 text-left text-sm text-green-400 hover:bg-dark-700 flex items-center gap-2"
              >
                <Play className="h-4 w-4" /> Iniciar Turno (8h)
              </button>
            )}
            <hr className="my-1 border-dark-700" />
            <button
              onClick={() => { onViewDetails(device); setShowDropdown(false); }}
              className="w-full px-4 py-2 text-left text-sm text-dark-300 hover:bg-dark-700 flex items-center gap-2"
            >
              <Eye className="h-4 w-4" /> Ver Detalhes
            </button>
            <button
              onClick={() => { if (confirm('Excluir este dispositivo?')) onDeleteDevice(device.id); setShowDropdown(false); }}
              className="w-full px-4 py-2 text-left text-sm text-red-400 hover:bg-dark-700 flex items-center gap-2"
            >
              <Trash2 className="h-4 w-4" /> Excluir
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function handleSort(key: string) {
  // Implementado no componente pai via useState
}

function formatRelativeTime(isoString: string): string {
  const date = new Date(isoString);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  if (diffMins < 1) return 'Agora';
  if (diffMins < 60) return `${diffMins}min`;
  if (diffHours < 24) return `${diffHours}h`;
  return `${diffDays}d`;
}

function TableSkeleton() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="bg-dark-700/50 border-b border-dark-700">
            {[...Array(10)].map((_, i) => (
              <th key={i} className="px-4 py-3">
                <div className="h-4 bg-dark-600 rounded w-24 animate-pulse" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-dark-700">
          {[...Array(5)].map((_, row) => (
            <tr key={row}>
              {[...Array(10)].map((_, col) => (
                <td key={col} className="px-4 py-4">
                  <div className="h-4 bg-dark-600 rounded w-20 animate-pulse" />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Import icons
import { Search, AlertTriangle, RotateCw, MapPin, Wifi, Trash2, Eye, MoreHorizontal, ChevronDown, ChevronUp, Play, Pause } from 'lucide-react';