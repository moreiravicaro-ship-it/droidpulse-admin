'use client';

import { Users, Smartphone, Play, TrendingUp, Clock, ListOrdered } from 'lucide-react';
import type { AdminStats } from '@/lib/auth';

interface StatsCardsProps {
  stats: AdminStats | null;
  isLoading?: boolean;
}

export function StatsCards({ stats, isLoading }: StatsCardsProps) {
  if (!stats) return <StatsSkeleton isLoading={isLoading} />;

  const cards = [
    {
      label: 'Licenças ativas',
      value: stats.active_licenses,
      icon: Users,
      color: 'text-green-300',
      bg: 'bg-green-500/10',
      detail: `${stats.total_licenses} no total · ${stats.expired_licenses} expirada(s)`,
    },
    {
      label: 'Aparelhos rodando',
      value: stats.running_devices,
      icon: Smartphone,
      color: 'text-purple-300',
      bg: 'bg-purple-500/10',
      detail: `${stats.total_devices} cadastrado(s) na farm`,
    },
    {
      label: 'Turnos hoje',
      value: stats.total_shifts_today,
      icon: Play,
      color: 'text-orange-300',
      bg: 'bg-orange-500/10',
      detail: `${stats.active_shifts} ativo(s) agora`,
    },
    {
      label: 'Tarefas na fila',
      value: stats.queued_tasks ?? '—',
      icon: ListOrdered,
      color: 'text-cyan-300',
      bg: 'bg-cyan-500/10',
      detail: 'Aguardando ou em execução',
    },
    {
      label: 'Receita estimada/mês',
      value: `R$ ${stats.revenue_estimate_monthly.toLocaleString('pt-BR')}`,
      icon: TrendingUp,
      color: 'text-yellow-300',
      bg: 'bg-yellow-500/10',
      detail: 'Estimativa pelas licenças ativas',
    },
    {
      label: 'Uso de proxy (GB)',
      value: stats.proxy_usage_gb.toFixed(1),
      icon: Clock,
      color: 'text-blue-300',
      bg: 'bg-blue-500/10',
      detail: 'Soma registrada nos aparelhos',
    },
  ];

  return (
    <ul className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3 xl:grid-cols-6" aria-label="Indicadores da farm">
      {cards.map((card) => (
        <li key={card.label} className="dp-card p-4 transition-colors hover:border-white/20 sm:p-5">
          <div className="flex items-start justify-between gap-2">
            <p className="text-xs font-medium uppercase tracking-wide text-dark-400">{card.label}</p>
            <span className={`${card.bg} ${card.color} flex-shrink-0 rounded-lg p-2`}>
              <card.icon aria-hidden="true" className="h-4 w-4 sm:h-5 sm:w-5" />
            </span>
          </div>
          <p className="mt-2 truncate text-2xl font-bold text-white" title={String(card.value)}>
            {card.value}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-dark-400">{card.detail}</p>
        </li>
      ))}
    </ul>
  );
}

function StatsSkeleton({ isLoading }: { isLoading?: boolean }) {
  return (
    <div role="status" aria-live="polite" aria-label={isLoading ? 'Carregando indicadores' : 'Indicadores indisponíveis'}>
      <span className="sr-only">{isLoading ? 'Carregando indicadores…' : 'Indicadores ainda não carregados.'}</span>
      <div aria-hidden="true" className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3 xl:grid-cols-6">
        {[...Array(6)].map((_, i) => (
          <div key={i} className="dp-card animate-pulse p-5">
            <div className="h-3 w-3/4 rounded bg-dark-700" />
            <div className="mt-3 h-8 w-1/2 rounded bg-dark-700" />
            <div className="mt-3 h-3 w-2/3 rounded bg-dark-700" />
          </div>
        ))}
      </div>
    </div>
  );
}
