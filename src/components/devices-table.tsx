'use client';

import { useEffect, useRef, useState } from 'react';
import {
  Smartphone,
  Play,
  Pause,
  RotateCw,
  MapPin,
  Wifi,
  Trash2,
  Eye,
  MoreHorizontal,
  ChevronDown,
  ChevronUp,
  Search,
  Server,
} from 'lucide-react';
import type { Device } from '@/lib/auth';
import { EmptyState, StatusPill, providerLabel, statusLabel } from './farm-status';

interface DevicesTableProps {
  devices: Device[];
  onStartShift: (hours: number) => void;
  onStopShift: (reason: string) => void;
  onRotateProxy: (deviceId: number) => void;
  onViewDetails: (device: Device) => void;
  onDeleteDevice: (deviceId: number) => void;
  isLoading?: boolean;
}

const COLUMNS: { key: string; label: string; sortable?: boolean }[] = [
  { key: 'instance_uid', label: 'Aparelho' },
  { key: 'status', label: 'Status' },
  { key: 'provider', label: 'Provedor' },
  { key: 'city_target', label: 'Cidade' },
  { key: 'current_proxy_city', label: 'Proxy' },
  { key: 'total_shift_hours', label: 'Horas de turno' },
  { key: 'total_data_mb', label: 'Dados (MB)' },
  { key: 'last_heartbeat', label: 'Último sinal' },
  { key: 'actions', label: 'Ações', sortable: false },
];

export function DevicesTable({
  devices,
  onStartShift,
  onStopShift,
  onRotateProxy,
  onViewDetails,
  onDeleteDevice,
  isLoading,
}: DevicesTableProps) {
  const [sortConfig, setSortConfig] = useState<{ key: string; direction: 'asc' | 'desc' }>({
    key: 'instance_uid',
    direction: 'asc',
  });
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');

  const handleSort = (key: string) =>
    setSortConfig((current) => ({
      key,
      direction: current.key === key && current.direction === 'asc' ? 'desc' : 'asc',
    }));

  const filteredDevices = [...devices]
    .sort((a, b) => {
      const aVal = a[sortConfig.key as keyof Device] ?? '';
      const bVal = b[sortConfig.key as keyof Device] ?? '';
      if (aVal < bVal) return sortConfig.direction === 'asc' ? -1 : 1;
      if (aVal > bVal) return sortConfig.direction === 'asc' ? 1 : -1;
      return 0;
    })
    .filter((device) => {
      const matchesStatus = filterStatus === 'all' || device.status === filterStatus;
      const query = searchQuery.trim().toLowerCase();
      const matchesSearch =
        !query ||
        device.instance_uid.toLowerCase().includes(query) ||
        device.city_target.toLowerCase().includes(query) ||
        (device.provider ?? '').toLowerCase().includes(query);
      return matchesStatus && matchesSearch;
    });

  const statuses = ['all', 'running', 'paused', 'stopped', 'starting', 'stopping', 'error', 'creating'];
  const hasFilters = filterStatus !== 'all' || searchQuery.trim() !== '';

  if (isLoading && devices.length === 0) {
    return (
      <section aria-label="Aparelhos" className="dp-card" aria-busy="true">
        <p role="status" aria-live="polite" className="sr-only">
          Carregando aparelhos…
        </p>
        <div aria-hidden="true" className="space-y-3 p-5">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="h-14 animate-pulse rounded-xl bg-dark-700/70" />
          ))}
        </div>
      </section>
    );
  }

  return (
    <section aria-labelledby="devices-title" className="dp-card overflow-hidden">
      <div className="flex flex-col gap-4 border-b border-white/10 p-4 sm:p-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h2 id="devices-title" className="text-lg font-semibold text-white">
            Aparelhos da farm
          </h2>
          <p className="mt-0.5 text-sm text-dark-400" aria-live="polite">
            {filteredDevices.length} de {devices.length} aparelho(s)
            {hasFilters ? ' com os filtros atuais' : ''}
          </p>
        </div>
        <div className="flex flex-col gap-3 sm:flex-row">
          <div>
            <label htmlFor="device-search" className="dp-label">
              Buscar
            </label>
            <div className="relative">
              <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-dark-400" />
              <input
                id="device-search"
                type="search"
                placeholder="UID, cidade ou provedor…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="dp-input pl-9 sm:w-64"
              />
            </div>
          </div>
          <div>
            <label htmlFor="device-status-filter" className="dp-label">
              Status
            </label>
            <select
              id="device-status-filter"
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="dp-input sm:w-48"
            >
              {statuses.map((s) => (
                <option key={s} value={s}>
                  {s === 'all' ? 'Todos os status' : statusLabel(s)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {devices.length === 0 ? (
        <EmptyState
          icon={Smartphone}
          title="Nenhum aparelho cadastrado ainda"
          description="Os aparelhos são criados junto com uma licença. Crie uma licença na aba Licenças para provisionar os primeiros aparelhos da farm."
        />
      ) : filteredDevices.length === 0 ? (
        <EmptyState
          icon={Search}
          title="Nenhum aparelho com esses filtros"
          description="Tente outro termo de busca ou limpe os filtros para ver todos os aparelhos."
          action={
            <button
              type="button"
              className="dp-btn-ghost"
              onClick={() => {
                setSearchQuery('');
                setFilterStatus('all');
              }}
            >
              Limpar filtros
            </button>
          }
        />
      ) : (
        <div className="overflow-x-auto" role="region" aria-label="Tabela de aparelhos (role horizontalmente em telas pequenas)" tabIndex={0}>
          <table className="w-full min-w-[880px] text-sm">
            <caption className="sr-only">Aparelhos cadastrados, com status, provedor e ações</caption>
            <thead>
              <tr className="border-b border-white/10 bg-dark-700/40 text-left">
                {COLUMNS.map((col) => {
                  const sorted = sortConfig.key === col.key;
                  return (
                    <th
                      key={col.key}
                      scope="col"
                      aria-sort={col.sortable === false ? undefined : sorted ? (sortConfig.direction === 'asc' ? 'ascending' : 'descending') : 'none'}
                      className="px-4 py-3 text-xs font-semibold uppercase tracking-wider text-dark-300"
                    >
                      {col.sortable === false ? (
                        col.label
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleSort(col.key)}
                          className="inline-flex items-center gap-1 rounded uppercase tracking-wider transition-colors hover:text-white"
                          aria-label={`Ordenar por ${col.label}`}
                        >
                          {col.label}
                          {sorted &&
                            (sortConfig.direction === 'asc' ? (
                              <ChevronUp aria-hidden="true" className="h-4 w-4" />
                            ) : (
                              <ChevronDown aria-hidden="true" className="h-4 w-4" />
                            ))}
                        </button>
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filteredDevices.map((device) => (
                <tr key={device.id} className="transition-colors hover:bg-dark-700/40">
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-3">
                      <span className="rounded-lg bg-primary-500/10 p-2 text-primary-300">
                        <Smartphone aria-hidden="true" className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <p className="break-all font-mono text-sm font-medium text-white">{device.instance_uid}</p>
                        <p className="text-xs text-dark-400">
                          ID {device.id} · porta ADB {device.adb_port}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-4">
                    <StatusPill status={device.status} pulse={device.status === 'running'} />
                  </td>
                  <td className="px-4 py-4">
                    <span className="inline-flex items-center gap-1.5 text-dark-200">
                      <Server aria-hidden="true" className="h-4 w-4 text-dark-400" />
                      {providerLabel(device.provider)}
                    </span>
                    <p className="mt-1 text-xs text-dark-400">
                      Provisionamento: {statusLabel(device.provider_status)}
                    </p>
                  </td>
                  <td className="px-4 py-4">
                    <span className="inline-flex items-center gap-1.5 text-dark-200">
                      <MapPin aria-hidden="true" className="h-4 w-4 text-dark-400" />
                      {device.city_target}
                    </span>
                  </td>
                  <td className="px-4 py-4">
                    <span className="inline-flex items-center gap-1.5 text-dark-200">
                      <Wifi aria-hidden="true" className="h-4 w-4 text-dark-400" />
                      {device.current_proxy_city || '—'}
                    </span>
                    <p className="mt-1 text-xs text-dark-400">
                      {statusLabel(device.proxy_status)}
                      {device.current_proxy_ip ? ` · ${device.current_proxy_ip}` : ''}
                    </p>
                  </td>
                  <td className="px-4 py-4 text-dark-200">{(device.total_shift_hours ?? 0).toFixed(1)}h</td>
                  <td className="px-4 py-4 text-dark-200">{(device.total_data_mb ?? 0).toFixed(1)}</td>
                  <td className="px-4 py-4 text-dark-300">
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
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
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
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const isRunning = device.status === 'running' || device.status === 'paused';

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    const onClick = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onClick);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onClick);
    };
  }, [open]);

  const itemClass =
    'flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm transition-colors hover:bg-dark-700';

  return (
    <div className="relative" ref={menuRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Ações do aparelho ${device.instance_uid}`}
        className="rounded-lg p-2 text-dark-300 transition-colors hover:bg-dark-700 hover:text-white"
      >
        <MoreHorizontal aria-hidden="true" className="h-5 w-5" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label={`Ações do aparelho ${device.instance_uid}`}
          className="absolute right-0 top-full z-20 mt-1 w-56 animate-fade-in rounded-xl border border-white/10 bg-dark-800 py-1 shadow-2xl"
        >
          {isRunning ? (
            <>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  onStopShift('manual');
                  setOpen(false);
                }}
                className={`${itemClass} text-red-300`}
              >
                <Pause aria-hidden="true" className="h-4 w-4" /> Parar turno
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  onRotateProxy(device.id);
                  setOpen(false);
                }}
                className={`${itemClass} text-blue-300`}
              >
                <RotateCw aria-hidden="true" className="h-4 w-4" /> Rotacionar proxy
              </button>
            </>
          ) : (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                onStartShift(8);
                setOpen(false);
              }}
              className={`${itemClass} text-green-300`}
            >
              <Play aria-hidden="true" className="h-4 w-4" /> Iniciar turno (8h)
            </button>
          )}
          <hr className="my-1 border-white/10" />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              onViewDetails(device);
              setOpen(false);
            }}
            className={`${itemClass} text-dark-100`}
          >
            <Eye aria-hidden="true" className="h-4 w-4" /> Ver detalhes
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              if (confirm(`Excluir o aparelho ${device.instance_uid}? Esta ação não pode ser desfeita.`)) {
                onDeleteDevice(device.id);
              }
            }}
            className={`${itemClass} text-red-300`}
          >
            <Trash2 aria-hidden="true" className="h-4 w-4" /> Excluir aparelho
          </button>
        </div>
      )}
    </div>
  );
}

function formatRelativeTime(isoString: string): string {
  const diffMs = Date.now() - new Date(isoString).getTime();
  if (Number.isNaN(diffMs)) return '—';
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);
  if (diffMins < 1) return 'Agora';
  if (diffMins < 60) return `há ${diffMins} min`;
  if (diffHours < 24) return `há ${diffHours}h`;
  return `há ${diffDays}d`;
}
