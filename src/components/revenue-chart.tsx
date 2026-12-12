'use client';

import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, AreaChart, Area } from 'recharts';
import { TrendingUp, DollarSign } from 'lucide-react';

interface RevenueChartProps {
  stats?: any;
}

export function RevenueChart({ stats }: RevenueChartProps) {
  // Gera dados mockados para o gráfico (em produção viria da API)
  const monthlyData = generateMockRevenueData(stats?.revenue_estimate_monthly || 0);

  return (
    <div className="bg-dark-800 rounded-xl border border-dark-700 p-6 h-full">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-yellow-500/20 rounded-lg">
            <DollarSign className="h-5 w-5 text-yellow-400" />
          </div>
          <div>
            <h3 className="font-semibold text-white">Receita Mensal Estimada</h3>
            <p className="text-sm text-dark-400">Projeção baseada em licenças ativas</p>
          </div>
        </div>
        <div className="text-right">
          <p className="text-2xl font-bold text-yellow-400">
            R$ {stats?.revenue_estimate_monthly?.toLocaleString('pt-BR') || '0'}
          </p>
          <p className="text-xs text-dark-400">/mês</p>
        </div>
      </div>

      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={monthlyData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="colorRevenue" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#fbbf24" stopOpacity={0.4} />
                <stop offset="95%" stopColor="#fbbf24" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#374151" vertical={false} />
            <XAxis
              dataKey="month"
              tick={{ fill: '#94a3b8', fontSize: 11 }}
              axisLine={{ stroke: '#374151' }}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: '#94a3b8', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(value) => `R$ ${(value / 1000).toFixed(0)}k`}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: '#1e293b',
                border: '1px solid #374151',
                borderRadius: '8px',
                color: '#f8fafc',
              }}
              formatter={(value: number) => [`R$ ${value.toLocaleString('pt-BR')}`, 'Receita']}
              labelFormatter={(month) => `Mês ${month}`}
            />
            <Area
              type="monotone"
              dataKey="revenue"
              stroke="#fbbf24"
              strokeWidth={2}
              fillOpacity={1}
              fill="url(#colorRevenue)"
            />
            <Line
              type="monotone"
              dataKey="target"
              stroke="#6366f1"
              strokeWidth={2}
              strokeDasharray="5 5"
              dot={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      <div className="flex items-center justify-center gap-6 mt-4 pt-4 border-t border-dark-700">
        <div className="flex items-center gap-2 text-sm text-dark-400">
          <div className="w-6 h-1 bg-yellow-400 rounded" />
          <span>Receita Real</span>
        </div>
        <div className="flex items-center gap-2 text-sm text-dark-400">
          <div className="w-6 h-1 border-t-2 border-dashed border-indigo-400" />
          <span>Meta Mensal</span>
        </div>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-3 gap-4 mt-6">
        <SummaryCard
          label="Mês Atual"
          value={`R$ ${monthlyData[monthlyData.length - 1]?.revenue?.toLocaleString('pt-BR') || '0'}`}
          trend="+12%"
          trendColor="text-green-400"
        />
        <SummaryCard
          label="Média Diária"
          value={`R$ ${Math.round((monthlyData[monthlyData.length - 1]?.revenue || 0) / 30).toLocaleString('pt-BR')}`}
          trend="+5%"
          trendColor="text-green-400"
        />
        <SummaryCard
          label="Projeção Anual"
          value={`R$ ${((monthlyData[monthlyData.length - 1]?.revenue || 0) * 12).toLocaleString('pt-BR')}`}
          trend="+8%"
          trendColor="text-green-400"
        />
      </div>
    </div>
  );
}

function SummaryCard({ label, value, trend, trendColor }: { label: string; value: string; trend: string; trendColor: string }) {
  return (
    <div className="bg-dark-700/50 rounded-lg p-4 border border-dark-600">
      <p className="text-xs text-dark-400 uppercase tracking-wide">{label}</p>
      <p className="text-lg font-bold text-white mt-1">{value}</p>
      <p className={`text-xs mt-2 ${trendColor}`}>{trend} vs mês anterior</p>
    </div>
  );
}

function generateMockRevenueData(currentMonthly: number) {
  const months = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
  const now = new Date();
  const currentMonth = now.getMonth();

  return months.slice(0, currentMonth + 1).map((month, i) => {
    // Simula crescimento gradual
    const baseRevenue = currentMonthly * (0.3 + (i / currentMonth) * 0.7);
    const variation = baseRevenue * (0.9 + Math.random() * 0.2);
    const target = currentMonthly * (1 + i * 0.05); // Meta crescente 5% ao mês

    return {
      month: month,
      revenue: Math.round(variation),
      target: Math.round(target),
    };
  });
}