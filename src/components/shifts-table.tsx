'use client';

import { useState } from 'react';

import { Play, Pause, StopCircle, Clock, RotateCw, MapPin, TrendingUp, ChevronDown, ChevronUp, AlertTriangle } from 'lucide-react';
import { Shift, Device } from '@/lib/auth';

interface ShiftsTableProps {
  shifts: Shift[];
  devices: Device[];
  isLoading?: boolean;
}

export function ShiftsTable({ shifts, devices, isLoading }: ShiftsTableProps) {
  const [sortConfig, setSortConfig] = useState<{ key: string; direction: 'asc' | 'desc' }>({ key: 'created_at', direction: 'desc' });
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [expandedRow, setExpandedRow] = useState<number | null>(null);

  const handleSort = (key: string) => setSortConfig((current) => ({ key, direction: current.key === key && current.direction === 'asc' ? 'desc' : 'asc' }));

  const deviceMap = new Map(devices.map(d => [d.id, d]));

  const sortedShifts = [...shifts].sort((a, b) => {
    const aVal = a[sortConfig.key as keyof Shift];
    const bVal = b[sortConfig.key as keyof Shift];
    if ((aVal ?? '') < (bVal ?? '')) return sortConfig.direction === 'asc' ? -1 : 1;
    if ((aVal ?? '') > (bVal ?? '')) return sortConfig.direction === 'asc' ? 1 : -1;
    return 0;
  });

  const filteredShifts = sortedShifts.filter(shift =>
    filterStatus === 'all' || shift.status === filterStatus
  );

  const statuses = ['all', 'active', 'paused', 'completed', 'failed', 'scheduled', 'starting', 'stopping', 'cancelled'];

  if (isLoading) {
    return <TableSkeleton />;
  }

  return (
    <div className="bg-dark-800 rounded-xl border border-dark-700 overflow-hidden">
      {/* Toolbar */}
      <div className="p-4 border-b border-dark-700 flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
        <h2 className="text-lg font-semibold">Histórico de Turnos</h2>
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

      <div className="overflow-x-auto">
        <table className="w-full" role="table">
          <thead>
            <tr className="bg-dark-700/50 border-b border-dark-700">
              {[
                { key: 'id', label: 'ID' },
                { key: 'device_id', label: 'Dispositivo' },
                { key: 'duration_hours', label: 'Duração' },
                { key: 'status', label: 'Status' },
                { key: 'started_at', label: 'Início' },
                { key: 'ended_at', label: 'Fim' },
                { key: 'gps_updates_count', label: 'GPS Updates' },
                { key: 'proxy_rotations_count', label: 'Proxy Rotations' },
                { key: 'data_mb_used', label: 'Dados (MB)' },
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
            {filteredShifts.length === 0 ? (
              <tr>
                <td colSpan={10} className="px-4 py-12 text-center text-dark-400">
                  {shifts.length === 0 ? 'Nenhum turno registrado' : 'Nenhum turno encontrado com os filtros atuais'}
                </td>
              </tr>
            ) : (
              filteredShifts.map((shift) => (
                <tr
                  key={shift.id}
                  className={`hover:bg-dark-700/50 transition-colors ${expandedRow === shift.id ? 'bg-dark-700/30' : ''}`}
                >
                  <td className="px-4 py-4 font-mono text-sm text-dark-300">#{shift.id}</td>
                  <td className="px-4 py-4">
                    <div className="flex items-center gap-2">
                      <MapPin className="h-4 w-4 text-dark-400" />
                      <span className="text-sm">
                        {deviceMap.get(shift.device_id)?.instance_uid || `Device #${shift.device_id}`}
                      </span>
                    </div>
                  </td>
                  <td className="px-4 py-4 text-sm text-dark-300">{shift.duration_hours}h</td>
                  <td className="px-4 py-4">
                    <ShiftStatusBadge status={shift.status} />
                  </td>
                  <td className="px-4 py-4 text-sm text-dark-300">
                    {shift.started_at ? formatDateTime(shift.started_at) : '—'}
                  </td>
                  <td className="px-4 py-4 text-sm text-dark-300">
                    {shift.ended_at ? formatDateTime(shift.ended_at) : shift.status === 'active' ? 'Em andamento' : '—'}
                  </td>
                  <td className="px-4 py-4 text-sm text-dark-300">{shift.gps_updates_count}</td>
                  <td className="px-4 py-4 text-sm text-dark-300">{shift.proxy_rotations_count}</td>
                  <td className="px-4 py-4 text-sm text-dark-300">{shift.data_mb_used.toFixed(1)}</td>
                  <td className="px-4 py-4">
                    <ShiftActions shift={shift} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ShiftStatusBadge({ status }: { status: string }) {
  const configs: Record<string, { label: string; className: string; icon: React.ComponentType<{ className?: string }> }> = {
    active: { label: 'Ativo', className: 'bg-green-500/20 text-green-400', icon: Play },
    paused: { label: 'Pausado', className: 'bg-yellow-500/20 text-yellow-400', icon: Pause },
    completed: { label: 'Concluído', className: 'bg-blue-500/20 text-blue-400', icon: StopCircle },
    failed: { label: 'Falhou', className: 'bg-red-500/20 text-red-400', icon: AlertTriangle },
    scheduled: { label: 'Agendado', className: 'bg-purple-500/20 text-purple-400', icon: Clock },
    starting: { label: 'Iniciando', className: 'bg-blue-500/20 text-blue-400', icon: RotateCw },
    stopping: { label: 'Parando', className: 'bg-orange-500/20 text-orange-400', icon: RotateCw },
    cancelled: { label: 'Cancelado', className: 'bg-dark-500 text-dark-300', icon: StopCircle },
  };

  const config = configs[status] || { label: status, className: 'bg-dark-500 text-dark-300', icon: Clock };
  const Icon = config.icon;

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${config.className}`}>
      <Icon className="h-3 w-3" />
      {config.label}
    </span>
  );
}

function ShiftActions({ shift }: { shift: Shift }) {
  if (shift.status === 'active' || shift.status === 'paused') {
    return (
      <span className="text-xs text-dark-400">
        {shift.status === 'active' ? (
          <span className="flex items-center gap-1 text-green-400">
            <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" /> Em execução
          </span>
        ) : (
          <span className="flex items-center gap-1 text-yellow-400">
            <Pause className="h-3 w-3" /> Pausado
          </span>
        )}
      </span>
    );
  }
  return <span className="text-xs text-dark-400">Finalizado</span>;
}


function formatDateTime(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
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