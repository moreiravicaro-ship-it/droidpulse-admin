'use client';

import { Cpu, Gauge, MonitorSmartphone, Server, Wifi } from 'lucide-react';

/**
 * Peças compartilhadas entre o painel admin e o portal do cliente.
 * Tudo aqui é apenas apresentação: nenhum dado é inventado — quando não há
 * aparelho real/streaming, mostramos um placeholder rotulado como tal.
 */

export const FARM_HARDWARE = 'Ryzen 5 2600X · RX 6600 · 32 GB RAM · Windows 11 · internet 1 Gb';

/** Estimativa de capacidade da farm caseira atual (não é garantia). */
export const FARM_CAPACITY = {
  tiktok: '3–4',
  light: '5',
  /** Teto usado só para a barra visual de ocupação estimada. */
  tiktokCeiling: 4,
} as const;

const PROVIDER_LABELS: Record<string, string> = {
  simulated: 'Simulado (sem aparelho real)',
  vmos: 'VMOS',
  redroid: 'redroid (farm local)',
};

export function providerLabel(provider?: string | null): string {
  if (!provider) return 'Não informado';
  return PROVIDER_LABELS[provider.toLowerCase()] ?? provider;
}

const STATUS_LABELS: Record<string, string> = {
  running: 'Rodando',
  active: 'Ativo',
  paused: 'Pausado',
  stopped: 'Parado',
  starting: 'Iniciando',
  stopping: 'Parando',
  creating: 'Criando',
  error: 'Erro',
  failed: 'Falhou',
  completed: 'Concluído',
  queued: 'Na fila',
  submitted: 'Enviado ao provedor',
  scheduled: 'Agendado',
  cancelled: 'Cancelado',
  expired: 'Expirado',
  not_provisioned: 'Não provisionado',
  provisioned: 'Provisionado',
  simulated: 'Simulação',
  not_configured: 'Não configurado',
  configured: 'Configurado',
  awaiting_payment: 'Aguardando pagamento',
  pending_payment: 'Aguardando pagamento',
  pending: 'Pendente',
  pending_approval: 'Aguardando aprovação',
  awaiting_approval: 'Aguardando aprovação',
  payment_reported: 'Pagamento informado',
  paid: 'Pago',
  approved: 'Aprovado',
  rejected: 'Recusado',
  suspended: 'Suspenso',
  disabled: 'Desativado',
};

export function statusLabel(status?: string | null): string {
  if (!status) return '—';
  return STATUS_LABELS[status.toLowerCase()] ?? status;
}

type Tone = 'green' | 'amber' | 'red' | 'blue' | 'slate' | 'purple';

const STATUS_TONES: Record<string, Tone> = {
  running: 'green',
  active: 'green',
  completed: 'blue',
  provisioned: 'green',
  configured: 'green',
  paused: 'amber',
  queued: 'amber',
  scheduled: 'purple',
  starting: 'blue',
  stopping: 'amber',
  creating: 'purple',
  submitted: 'blue',
  simulated: 'amber',
  stopped: 'slate',
  cancelled: 'slate',
  not_provisioned: 'slate',
  not_configured: 'slate',
  error: 'red',
  failed: 'red',
  expired: 'red',
  awaiting_payment: 'amber',
  pending_payment: 'amber',
  pending: 'amber',
  pending_approval: 'purple',
  awaiting_approval: 'purple',
  payment_reported: 'blue',
  paid: 'green',
  approved: 'green',
  rejected: 'red',
  suspended: 'red',
  disabled: 'slate',
};

const TONE_CLASSES: Record<Tone, string> = {
  green: 'bg-green-500/15 text-green-300 ring-green-500/30',
  amber: 'bg-amber-500/15 text-amber-300 ring-amber-500/30',
  red: 'bg-red-500/15 text-red-300 ring-red-500/30',
  blue: 'bg-blue-500/15 text-blue-300 ring-blue-500/30',
  purple: 'bg-purple-500/15 text-purple-300 ring-purple-500/30',
  slate: 'bg-dark-600/60 text-dark-200 ring-dark-500/40',
};

const DOT_CLASSES: Record<Tone, string> = {
  green: 'bg-green-400',
  amber: 'bg-amber-400',
  red: 'bg-red-400',
  blue: 'bg-blue-400',
  purple: 'bg-purple-400',
  slate: 'bg-dark-400',
};

export function StatusPill({ status, pulse = false }: { status?: string | null; pulse?: boolean }) {
  const key = (status ?? '').toLowerCase();
  const tone = STATUS_TONES[key] ?? 'slate';
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${TONE_CLASSES[tone]}`}
    >
      <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]} ${pulse ? 'animate-pulse' : ''}`} />
      {statusLabel(status)}
    </span>
  );
}

export function ProviderPill({ provider }: { provider?: string | null }) {
  const simulated = (provider ?? 'simulated').toLowerCase() === 'simulated';
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${
        simulated ? TONE_CLASSES.amber : TONE_CLASSES.blue
      }`}
    >
      <Server aria-hidden="true" className="h-3.5 w-3.5" />
      Provedor: {providerLabel(provider)}
    </span>
  );
}

/**
 * Placeholder honesto da tela remota. Não simula imagem de aparelho:
 * deixa explícito que aguarda aparelho real e que o streaming não está
 * configurado.
 */
export function RemoteScreenPlaceholder({
  simulated = true,
  compact = false,
  label,
}: {
  simulated?: boolean;
  compact?: boolean;
  label?: string;
}) {
  return (
    <div
      role="img"
      aria-label={
        label ??
        (simulated
          ? 'Tela remota indisponível: aguardando aparelho real, streaming não configurado'
          : 'Tela remota indisponível: streaming não configurado')
      }
      className={`relative flex w-full flex-col items-center justify-center gap-2 overflow-hidden rounded-xl border border-dashed border-dark-500/70 bg-dark-900/70 text-center ${
        compact ? 'aspect-[16/10] px-3 py-4' : 'aspect-[9/16] max-h-80 px-4 py-6'
      }`}
    >
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,rgba(90,107,255,0.18),transparent_60%)]" />
      <MonitorSmartphone aria-hidden="true" className={`${compact ? 'h-7 w-7' : 'h-10 w-10'} relative text-dark-400`} />
      <p className="relative text-sm font-semibold text-dark-200">
        {simulated ? 'Aguardando aparelho real' : 'Tela remota indisponível'}
      </p>
      <p className="relative max-w-[16rem] text-xs leading-relaxed text-dark-400">
        Streaming não configurado — nenhuma imagem ao vivo é exibida aqui por enquanto.
      </p>
    </div>
  );
}

/**
 * Cartão de status/capacidade da farm caseira. Os números de capacidade são
 * sempre rotulados como estimativa.
 */
export function FarmCapacityCard({
  providerMode,
  runningDevices,
  totalDevices,
  queuedTasks,
}: {
  providerMode?: string | null;
  runningDevices?: number;
  totalDevices?: number;
  queuedTasks?: number;
}) {
  const running = runningDevices ?? 0;
  const occupancy = Math.min(100, Math.round((running / FARM_CAPACITY.tiktokCeiling) * 100));
  const overEstimate = running > FARM_CAPACITY.tiktokCeiling;

  return (
    <section aria-labelledby="farm-capacity-title" className="dp-card p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="rounded-xl bg-primary-500/15 p-2.5 text-primary-300">
            <Cpu aria-hidden="true" className="h-5 w-5" />
          </span>
          <div>
            <h2 id="farm-capacity-title" className="text-base font-semibold text-white">
              Farm Android em casa
            </h2>
            <p className="mt-0.5 text-sm text-dark-400">{FARM_HARDWARE}</p>
          </div>
        </div>
        <ProviderPill provider={providerMode} />
      </div>

      <dl className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl bg-dark-700/50 p-3.5 ring-1 ring-inset ring-white/5">
          <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">TikTok simultâneos</dt>
          <dd className="mt-1 text-xl font-bold text-white">
            {FARM_CAPACITY.tiktok}{' '}
            <span className="text-xs font-medium text-amber-300">(estimativa)</span>
          </dd>
        </div>
        <div className="rounded-xl bg-dark-700/50 p-3.5 ring-1 ring-inset ring-white/5">
          <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Apps leves</dt>
          <dd className="mt-1 text-xl font-bold text-white">
            até {FARM_CAPACITY.light}{' '}
            <span className="text-xs font-medium text-amber-300">(estimativa)</span>
          </dd>
        </div>
        <div className="rounded-xl bg-dark-700/50 p-3.5 ring-1 ring-inset ring-white/5">
          <dt className="text-xs font-medium uppercase tracking-wide text-dark-400">Rodando agora</dt>
          <dd className="mt-1 text-xl font-bold text-white">
            {running}
            {typeof totalDevices === 'number' && (
              <span className="text-sm font-medium text-dark-400"> / {totalDevices} cadastrados</span>
            )}
          </dd>
        </div>
        <div className="rounded-xl bg-dark-700/50 p-3.5 ring-1 ring-inset ring-white/5">
          <dt className="flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-dark-400">
            <Wifi aria-hidden="true" className="h-3.5 w-3.5" /> Fila de tarefas
          </dt>
          <dd className="mt-1 text-xl font-bold text-white">
            {typeof queuedTasks === 'number' ? queuedTasks : '—'}
          </dd>
        </div>
      </dl>

      <div className="mt-5">
        <div className="flex items-center justify-between gap-2 text-xs text-dark-400">
          <span className="inline-flex items-center gap-1.5">
            <Gauge aria-hidden="true" className="h-3.5 w-3.5" />
            Ocupação estimada (base: {FARM_CAPACITY.tiktokCeiling} TikTok simultâneos)
          </span>
          <span aria-hidden="true">{occupancy}%</span>
        </div>
        <div
          role="progressbar"
          aria-label="Ocupação estimada da farm"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={occupancy}
          aria-valuetext={`${running} aparelho(s) rodando; capacidade estimada de ${FARM_CAPACITY.tiktok} TikTok simultâneos`}
          className="mt-2 h-2 overflow-hidden rounded-full bg-dark-700"
        >
          <div
            className={`h-full rounded-full transition-all ${overEstimate ? 'bg-amber-400' : 'bg-gradient-to-r from-primary-500 to-cyan-400'}`}
            style={{ width: `${occupancy}%` }}
          />
        </div>
        <p className="mt-2 text-xs leading-relaxed text-dark-400">
          Capacidade é uma <strong className="text-dark-200">estimativa</strong> para o hardware atual, não uma
          garantia: o limite real depende do app, da resolução e da temperatura.
          {overEstimate && (
            <span className="text-amber-300"> Há mais aparelhos rodando do que a estimativa — espere lentidão ou fila.</span>
          )}
        </p>
      </div>
    </section>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean | 'true' | 'false' }>;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-4 py-10 text-center">
      <span className="rounded-2xl bg-dark-700/70 p-3 text-dark-300">
        <Icon aria-hidden="true" className="h-6 w-6" />
      </span>
      <p className="mt-3 font-medium text-dark-100">{title}</p>
      {description && <p className="mt-1 max-w-md text-sm leading-relaxed text-dark-400">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
