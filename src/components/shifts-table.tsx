'use client';

import { useState } from 'react';
import { Clock, ChevronDown, ChevronUp, Search } from 'lucide-react';
import type { Shift, Device } from '@/lib/auth';
import { EmptyState, StatusPill, statusLabel } from './farm-status';

interface ShiftsTableProps {
  shifts: Shift[];
  devices: Device[];
  isLoading?: boolean;
}

const COLUMNS: { key: string; label: string }[] = [
  { key: 'id', label: 'Turno' },
  { key: 'device_id', label: 'Aparelho' },
  { key: 'status', label: 'Status' },
  { key: 'duration_hours', label: 'Duração' },
  { key: 'started_at', label: 'Início' },
  { key: 'ended_at', label: 'Fim' },
  { key: 'gps_updates_count', label: 'GPS' },
  { key: 'proxy_rotations_count', label: 'Rotações de proxy' },
  { key: 'data_mb_used', label: 'Dados (MB)' },
];

export function ShiftsTable({ shifts, devices, isLoading }: ShiftsTableProps) {
  const [sortConfig, setSortConfig] = useState<{ key: string; direction: 'asc' | 'desc' }>({
    key: 'id',
    direction: 'desc',
  });
  const [filterStatus, setFilterStatus] = useState<string>('all');

  const handleSort = (key: string) =>
    setSortConfig((current) => ({
      key,
      direction: current.key === key && current.direction === 'asc' ? 'desc' : 'asc',
    }));

  const deviceMap = new Map(devices.map((d) => [d.id, d]));

  const filteredShifts = [...shifts]
    .sort((a, b) => {
      const aVal = a[sortConfig.key as keyof Shift] ?? '';
      const bVal = b[sortConfig.key as keyof Shift] ?? '';
      if (aVal < bVal) return sortConfig.direction === 'asc' ? -1 : 1;
      if (aVal > bVal) return sortConfig.direction === 'asc' ? 1 : -1;
      return 0;
    })
    .filter((shift) => filterStatus === 'all' || shift.status === filterStatus);

  const statuses = ['all', 'active', 'paused', 'completed', 'failed', 'scheduled', 'starting', 'stopping', 'cancelled'];

  if (isLoading && shifts.length === 0) {
    return (
      <section aria-label="Turnos" className="dp-card" aria-busy="true">
        <p role="status" aria-live="polite" className="sr-only">
          Carregando turnos…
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
    <section aria-labelledby="shifts-title" className="dp-card overflow-hidden">
      <div className="flex flex-col gap-4 border-b border-white/10 p-4 sm:p-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="shifts-title" className="text-lg font-semibold text-white">
            Histórico de turnos
          </h2>
          <p className="mt-0.5 text-sm text-dark-400" aria-live="polite">
            {filteredShifts.length} de {shifts.length} turno(s)
            {filterStatus !== 'all' ? ` com status “${statusLabel(filterStatus)}”` : ''}
          </p>
        </div>
        <div>
          <label htmlFor="shift-status-filter" className="dp-label">
            Status
          </label>
          <select
            id="shift-status-filter"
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

      {shifts.length === 0 ? (
        <EmptyState
          icon={Clock}
          title="Nenhum turno registrado ainda"
          description="Quando um aparelho iniciar um turno, o histórico (duração, GPS, proxy e dados) aparece aqui."
        />
      ) : filteredShifts.length === 0 ? (
        <EmptyState
          icon={Search}
          title="Nenhum turno com esse status"
          description="Troque o filtro de status para ver outros turnos."
          action={
            <button type="button" className="dp-btn-ghost" onClick={() => setFilterStatus('all')}>
              Mostrar todos
            </button>
          }
        />
      ) : (
        <div className="overflow-x-auto" role="region" aria-label="Tabela de turnos (role horizontalmente em telas pequenas)" tabIndex={0}>
          <table className="w-full min-w-[820px] text-sm">
            <caption className="sr-only">Turnos dos aparelhos, com status e consumo</caption>
            <thead>
              <tr className="border-b border-white/10 bg-dark-700/40 text-left">
                {COLUMNS.map((col) => {
                  const sorted = sortConfig.key === col.key;
                  return (
                    <th
                      key={col.key}
                      scope="col"
                      aria-sort={sorted ? (sortConfig.direction === 'asc' ? 'ascending' : 'descending') : 'none'}
                      className="px-4 py-3 text-xs font-semibold uppercase tracking-wider text-dark-300"
                    >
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
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filteredShifts.map((shift) => (
                <tr key={shift.id} className="transition-colors hover:bg-dark-700/40">
                  <td className="px-4 py-4 font-mono text-dark-200">#{shift.id}</td>
                  <td className="px-4 py-4">
                    <span className="break-all font-mono text-dark-100">
                      {deviceMap.get(shift.device_id)?.instance_uid ?? `Aparelho #${shift.device_id}`}
                    </span>
                  </td>
                  <td className="px-4 py-4">
                    <StatusPill status={shift.status} pulse={shift.status === 'active'} />
                  </td>
                  <td className="px-4 py-4 text-dark-200">{shift.duration_hours}h</td>
                  <td className="px-4 py-4 text-dark-200">{shift.started_at ? formatDateTime(shift.started_at) : '—'}</td>
                  <td className="px-4 py-4 text-dark-200">
                    {shift.ended_at ? formatDateTime(shift.ended_at) : shift.status === 'active' ? 'Em andamento' : '—'}
                  </td>
                  <td className="px-4 py-4 text-dark-200">{shift.gps_updates_count}</td>
                  <td className="px-4 py-4 text-dark-200">{shift.proxy_rotations_count}</td>
                  <td className="px-4 py-4 text-dark-200">{(shift.data_mb_used ?? 0).toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function formatDateTime(isoString: string): string {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
