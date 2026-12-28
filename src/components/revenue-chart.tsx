'use client';

import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { DollarSign, TrendingUp } from 'lucide-react';
import { EmptyState } from './farm-status';
import type { AdminStats } from '@/lib/auth';

interface RevenueChartProps {
  stats?: AdminStats | null;
  isLoading?: boolean;
}

export function RevenueChart({ stats, isLoading }: RevenueChartProps) {
  const currentRevenue = stats?.revenue_estimate_monthly ?? 0;
  // Só existe a estimativa atual vinda do backend — sem série histórica,
  // o gráfico mostra um único ponto rotulado, sem inventar meses anteriores.
  const monthlyData = [{ month: 'Atual', revenue: currentRevenue }];

  return (
    <section aria-labelledby="revenue-title" className="dp-card flex h-full flex-col p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="rounded-xl bg-yellow-500/15 p-2.5 text-yellow-300">
            <DollarSign aria-hidden="true" className="h-5 w-5" />
          </span>
          <div>
            <h2 id="revenue-title" className="font-semibold text-white">
              Receita mensal estimada
            </h2>
            <p className="text-sm text-dark-400">Projeção pelas licenças ativas (sem histórico mensal ainda)</p>
          </div>
        </div>
        <p className="text-right">
          <span className="block text-2xl font-bold text-yellow-300">
            R$ {currentRevenue.toLocaleString('pt-BR')}
          </span>
          <span className="text-xs text-dark-400">por mês (estimativa)</span>
        </p>
      </div>

      {!stats ? (
        <div role="status" aria-live="polite">
          <EmptyState
            icon={TrendingUp}
            title={isLoading ? 'Carregando estimativa…' : 'Estimativa indisponível'}
            description={
              isLoading
                ? 'Buscando os números da farm no servidor.'
                : 'Não foi possível carregar as estatísticas. Use “Atualizar” no topo do painel.'
            }
          />
        </div>
      ) : currentRevenue === 0 ? (
        <EmptyState
          icon={TrendingUp}
          title="Nenhuma receita estimada ainda"
          description="Quando houver licenças ativas, a projeção mensal aparece aqui."
        />
      ) : (
        <>
          <div className="mt-4 h-52" role="img" aria-label={`Gráfico da receita mensal estimada atual: R$ ${currentRevenue.toLocaleString('pt-BR')}`}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthlyData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="colorRevenue" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#fbbf24" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#fbbf24" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" vertical={false} />
                <XAxis dataKey="month" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={{ stroke: '#334155' }} tickLine={false} />
                <YAxis
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(value: number) => `R$ ${(value / 1000).toFixed(0)}k`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#1e293b',
                    border: '1px solid #334155',
                    borderRadius: '8px',
                    color: '#f8fafc',
                  }}
                  formatter={(value: number) => [`R$ ${value.toLocaleString('pt-BR')}`, 'Estimativa atual']}
                />
                <Area type="monotone" dataKey="revenue" stroke="#fbbf24" strokeWidth={2} fillOpacity={1} fill="url(#colorRevenue)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          <dl className="mt-5 grid grid-cols-1 gap-3 border-t border-white/10 pt-5 min-[420px]:grid-cols-3">
            <SummaryCard label="Mês atual" value={`R$ ${currentRevenue.toLocaleString('pt-BR')}`} />
            <SummaryCard label="Média diária" value={`R$ ${Math.round(currentRevenue / 30).toLocaleString('pt-BR')}`} />
            <SummaryCard label="Projeção anual" value={`R$ ${(currentRevenue * 12).toLocaleString('pt-BR')}`} />
          </dl>
          <p className="mt-3 text-xs text-dark-400">Valores estimados a partir das licenças ativas; não são faturamento confirmado.</p>
        </>
      )}
    </section>
  );
}

function SummaryCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-dark-700/50 p-3.5 ring-1 ring-inset ring-white/5">
      <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">{label}</dt>
      <dd className="mt-1 truncate text-base font-bold text-white" title={value}>
        {value}
      </dd>
    </div>
  );
}
