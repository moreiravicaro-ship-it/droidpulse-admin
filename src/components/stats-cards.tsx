'use client';

import { Users, Smartphone, Play, TrendingUp, AlertTriangle, Clock } from 'lucide-react';

interface StatsCardsProps {
  stats: any;
}

export function StatsCards({ stats }: StatsCardsProps) {
  if (!stats) return <StatsSkeleton />;

  const cards = [
    {
      label: 'Total de Licenças',
      value: stats.total_licenses,
      icon: Users,
      color: 'text-blue-400',
      bg: 'bg-blue-500/10',
      trend: '+2 esta semana',
      trendColor: 'text-green-400',
    },
    {
      label: 'Licenças Ativas',
      value: stats.active_licenses,
      icon: Users,
      color: 'text-green-400',
      bg: 'bg-green-500/10',
      trend: `${stats.expired_licenses} expiradas`,
      trendColor: stats.expired_licenses > 0 ? 'text-red-400' : 'text-green-400',
    },
    {
      label: 'Dispositivos Totais',
      value: stats.total_devices,
      icon: Smartphone,
      color: 'text-purple-400',
      bg: 'bg-purple-500/10',
      trend: `${stats.running_devices} rodando`,
      trendColor: 'text-green-400',
    },
    {
      label: 'Turnos Hoje',
      value: stats.total_shifts_today,
      icon: Play,
      color: 'text-orange-400',
      bg: 'bg-orange-500/10',
      trend: `${stats.active_shifts} ativos agora`,
      trendColor: 'text-green-400',
    },
    {
      label: 'Receita Estimada/Mês',
      value: `R$ ${stats.revenue_estimate_monthly.toLocaleString('pt-BR')}`,
      icon: TrendingUp,
      color: 'text-yellow-400',
      bg: 'bg-yellow-500/10',
      trend: 'Baseado em licenças ativas',
      trendColor: 'text-dark-400',
    },
    {
      label: 'Uso de Proxy (GB)',
      value: stats.proxy_usage_gb.toFixed(1),
      icon: Clock,
      color: 'text-cyan-400',
      bg: 'bg-cyan-500/10',
      trend: 'Últimos 30 dias',
      trendColor: 'text-dark-400',
    },
  ];

  return (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
      {cards.map((card, i) => (
        <StatCard key={i} {...card} />
      ))}
    </div>
  );
}

function StatCard({
  label,
  value,
  icon: Icon,
  color,
  bg,
  trend,
  trendColor,
}: {
  label: string;
  value: string | number;
  icon: React.ComponentType<{ className?: string }>;
  color: string;
  bg: string;
  trend: string;
  trendColor: string;
}) {
  return (
    <div className="bg-dark-800 rounded-xl p-6 border border-dark-700 hover:border-dark-600 transition-colors">
      <div className="flex items-start justify-between">
        <div className="flex-1 min-w-0">
          <p className="text-sm text-dark-400 truncate">{label}</p>
          <p className="text-2xl font-bold text-white mt-1 truncate">{value}</p>
          <p className={`text-xs mt-2 ${trendColor}`}>{trend}</p>
        </div>
        <div className={`${bg} ${color} p-3 rounded-lg flex-shrink-0`}>
          <Icon className="h-6 w-6" />
        </div>
      </div>
    </div>
  );
}

function StatsSkeleton() {
  return (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
      {[...Array(6)].map((_, i) => (
        <div key={i} className="bg-dark-800 rounded-xl p-6 border border-dark-700 animate-pulse">
          <div className="flex items-start justify-between">
            <div className="flex-1">
              <div className="h-4 bg-dark-700 rounded w-3/4 mb-2" />
              <div className="h-8 bg-dark-700 rounded w-1/2 mb-2" />
              <div className="h-3 bg-dark-700 rounded w-1/3" />
            </div>
            <div className="h-12 w-12 bg-dark-700 rounded-lg flex-shrink-0" />
          </div>
        </div>
      ))}
    </div>
  );
}