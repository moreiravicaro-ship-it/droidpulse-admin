'use client';

import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { AlertTriangle, LifeBuoy, ListTodo, Loader2, Mail, MessageCircle, RefreshCw, Users } from 'lucide-react';
import { EmptyState, StatusPill, providerLabel } from './farm-status';
import { API_URL } from '@/lib/api-url';
import { formatBrl } from '@/lib/plans';
import type { License } from '@/lib/auth';

/**
 * Visões administrativas interligadas ao mesmo backend/banco do portal:
 * - Clientes: tenta GET /admin/customers; se ainda não existir, deriva os
 *   cadastros reais de GET /admin/orders + licenças já carregadas (mesmo DB).
 * - Tarefas: GET /admin/tasks (tarefas de todos os clientes).
 * - Suporte: GET /public/support + /public/config + pedidos aguardando.
 */

function adminClient(adminToken: string | null) {
  return axios.create({
    baseURL: API_URL,
    timeout: 30000,
    headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
  });
}

function extractItems(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.customers)) return data.customers;
  if (Array.isArray(data?.orders)) return data.orders;
  if (Array.isArray(data?.data)) return data.data;
  return [];
}

interface CustomerRow {
  key: string;
  name?: string;
  email: string;
  phone?: string;
  status?: string;
  createdAt?: string;
  orders: number;
  pendingOrders: number;
  licenses: number;
  source: string;
}

export function AdminCustomers({
  adminToken,
  licenses,
}: {
  adminToken: string | null;
  licenses: License[];
}) {
  const [rows, setRows] = useState<CustomerRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [derived, setDerived] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const byEmail = new Map<string, CustomerRow>();
    const ensure = (email: string): CustomerRow => {
      const key = email.toLowerCase();
      if (!byEmail.has(key)) {
        byEmail.set(key, { key, email, orders: 0, pendingOrders: 0, licenses: 0, source: '' });
      }
      return byEmail.get(key)!;
    };
    try {
      let fromCustomersEndpoint = false;
      try {
        const response = await adminClient(adminToken).get('/admin/customers', {
          params: { page: 1, page_size: 200 },
        });
        for (const raw of extractItems(response.data)) {
          const email = String(raw?.email ?? '').trim();
          if (!email) continue;
          const row = ensure(email);
          row.name = raw?.name ?? row.name;
          row.phone = raw?.phone ?? row.phone;
          row.status = raw?.status ?? row.status;
          row.createdAt = raw?.created_at ?? row.createdAt;
          row.source = 'cadastro';
        }
        fromCustomersEndpoint = true;
      } catch (err: any) {
        if (![404, 405, 501].includes(err?.response?.status)) throw err;
      }

      const ordersResponse = await adminClient(adminToken).get('/admin/orders', {
        params: { page: 1, page_size: 200 },
      });
      for (const raw of extractItems(ordersResponse.data)) {
        const email = String(raw?.customer_email ?? raw?.customer?.email ?? '').trim();
        if (!email) continue;
        const row = ensure(email);
        row.name = raw?.customer_name ?? row.name;
        row.orders += 1;
        if (['pending_payment', 'pending_approval'].includes(raw?.status)) row.pendingOrders += 1;
        if (!row.source) row.source = 'pedidos';
      }

      for (const license of licenses) {
        const row = ensure(license.client_email);
        row.licenses += 1;
        if (!row.source) row.source = 'licenças';
      }

      setDerived(!fromCustomersEndpoint);
      setRows(Array.from(byEmail.values()).sort((a, b) => a.email.localeCompare(b.email)));
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Não foi possível carregar os clientes.');
    } finally {
      setLoading(false);
    }
  }, [adminToken, licenses]);

  useEffect(() => {
    load();
    const timer = setInterval(() => load().catch(() => undefined), 10000);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <section aria-labelledby="admin-customers-title" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="admin-customers-title" className="text-xl font-semibold text-white">
            Clientes e cadastros
          </h2>
          <p className="mt-0.5 text-sm text-dark-400">
            {rows.length} cliente(s) no mesmo banco do portal.
            {derived
              ? ' Lista derivada de pedidos e licenças (endpoint /admin/customers ainda não exposto).'
              : ''}
          </p>
        </div>
        <button type="button" onClick={load} disabled={loading} className="dp-btn-ghost">
          <RefreshCw aria-hidden="true" className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Atualizar
        </button>
      </div>

      {error && (
        <div role="alert" className="dp-alert-error">
          <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
          <p>{error}</p>
        </div>
      )}

      <div className="dp-card overflow-hidden">
        {loading && rows.length === 0 ? (
          <p role="status" aria-live="polite" className="flex items-center gap-2 p-5 text-sm text-dark-300">
            <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> Carregando clientes…
          </p>
        ) : rows.length === 0 ? (
          <EmptyState
            icon={Users}
            title="Nenhum cliente ainda"
            description="Cadastros feitos no portal do cliente, pedidos e licenças aparecem aqui automaticamente."
          />
        ) : (
          <ul className="divide-y divide-white/5">
            {rows.map((row) => (
              <li key={row.key} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between sm:p-5">
                <div className="min-w-0">
                  <p className="break-all font-semibold text-white">
                    {row.name ? `${row.name} · ` : ''}
                    {row.email}
                  </p>
                  <p className="mt-1 text-sm text-dark-400">
                    {row.phone ? `${row.phone} · ` : ''}
                    {row.orders} pedido(s)
                    {row.pendingOrders > 0 ? ` (${row.pendingOrders} aguardando)` : ''} · {row.licenses} licença(s)
                    {row.createdAt ? ` · cadastro em ${new Date(row.createdAt).toLocaleDateString('pt-BR')}` : ''}
                    {row.source ? ` · via ${row.source}` : ''}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {row.status && <StatusPill status={row.status} />}
                  {row.pendingOrders > 0 && <StatusPill status="pending_approval" />}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

interface AdminTask {
  id: number;
  device_id: number;
  customer_id?: number;
  task_type: string;
  status: string;
  provider: string;
  simulated?: boolean;
  error?: string;
  result?: { message?: string } | null;
  created_at?: string;
}

export function AdminTasks({ adminToken }: { adminToken: string | null }) {
  const [tasks, setTasks] = useState<AdminTask[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await adminClient(adminToken).get('/admin/tasks', {
        params: { page: 1, page_size: 100 },
      });
      setTasks(extractItems(response.data));
      setError(null);
    } catch (err: any) {
      setError(
        [404, 405, 501].includes(err?.response?.status)
          ? 'Endpoint de tarefas do admin ainda não disponível neste ambiente.'
          : err?.response?.data?.detail || 'Não foi possível carregar as tarefas.',
      );
    } finally {
      setLoading(false);
    }
  }, [adminToken]);

  useEffect(() => {
    load();
    const timer = setInterval(() => load().catch(() => undefined), 5000);
    return () => clearInterval(timer);
  }, [load]);

  const queued = tasks.filter((task) => ['queued', 'running', 'submitted'].includes(task.status)).length;

  return (
    <section aria-labelledby="admin-tasks-title" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="admin-tasks-title" className="text-xl font-semibold text-white">
            Tarefas de todos os clientes
          </h2>
          <p className="mt-0.5 text-sm text-dark-400">
            {tasks.length} tarefa(s) recentes · {queued} na fila/executando. Atualiza a cada 5s.
          </p>
        </div>
        <button type="button" onClick={load} disabled={loading} className="dp-btn-ghost">
          <RefreshCw aria-hidden="true" className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Atualizar
        </button>
      </div>

      {error && (
        <div role="alert" className="dp-alert-error">
          <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
          <p>{error}</p>
        </div>
      )}

      <div className="dp-card overflow-hidden">
        {loading && tasks.length === 0 ? (
          <p role="status" aria-live="polite" className="flex items-center gap-2 p-5 text-sm text-dark-300">
            <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> Carregando tarefas…
          </p>
        ) : tasks.length === 0 ? (
          <EmptyState
            icon={ListTodo}
            title="Nenhuma tarefa ainda"
            description="Tarefas enviadas pelos clientes no portal aparecem aqui em tempo quase real."
          />
        ) : (
          <ul className="divide-y divide-white/5">
            {tasks.map((task) => (
              <li key={task.id} className="p-4 sm:p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-medium text-white">
                    #{task.id} {task.task_type}{' '}
                    <span className="text-sm font-normal text-dark-400">
                      · aparelho #{task.device_id}
                      {task.customer_id ? ` · cliente #${task.customer_id}` : ''}
                    </span>
                  </p>
                  <StatusPill status={task.status} pulse={task.status === 'running'} />
                </div>
                <p className="mt-1 text-xs text-dark-400">
                  {providerLabel(task.provider)}
                  {task.created_at ? ` · ${new Date(task.created_at).toLocaleString('pt-BR')}` : ''}
                </p>
                {task.result?.message && <p className="mt-2 text-sm text-dark-200">{task.result.message}</p>}
                {task.error && <p className="mt-2 text-sm text-red-300">{task.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

export function AdminSupport({ adminToken, onOpenOrders }: { adminToken: string | null; onOpenOrders?: () => void }) {
  const [support, setSupport] = useState<{ email?: string | null; whatsapp?: string | null; url?: string | null } | null>(null);
  const [config, setConfig] = useState<{ pix_configured?: boolean; provider_mode?: string; simulated?: boolean } | null>(null);
  const [pending, setPending] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const [supportRes, configRes, ordersRes] = await Promise.allSettled([
      axios.get(`${API_URL}/public/support`, { timeout: 10000 }),
      axios.get(`${API_URL}/public/config`, { timeout: 10000 }),
      adminClient(adminToken).get('/admin/orders', { params: { page: 1, page_size: 100 } }),
    ]);
    if (supportRes.status === 'fulfilled') setSupport(supportRes.value.data?.support ?? null);
    if (configRes.status === 'fulfilled') setConfig(configRes.value.data ?? null);
    if (ordersRes.status === 'fulfilled') {
      setPending(
        extractItems(ordersRes.value.data).filter((order) =>
          ['pending_payment', 'pending_approval'].includes(order.status),
        ),
      );
    }
    setLoading(false);
  }, [adminToken]);

  useEffect(() => {
    load();
    const timer = setInterval(() => load().catch(() => undefined), 10000);
    return () => clearInterval(timer);
  }, [load]);

  const whatsappDigits = (support?.whatsapp ?? '').replace(/\D/g, '');

  return (
    <section aria-labelledby="admin-support-title" className="space-y-4">
      <div>
        <h2 id="admin-support-title" className="text-xl font-semibold text-white">
          Suporte e configuração
        </h2>
        <p className="mt-0.5 text-sm text-dark-400">
          Canais que o cliente vê no portal e pendências que precisam de você.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="dp-card p-5 sm:p-6">
          <h3 className="flex items-center gap-2 font-semibold text-white">
            <LifeBuoy aria-hidden="true" className="h-5 w-5 text-primary-300" />
            Canal de suporte exibido ao cliente
          </h3>
          {loading ? (
            <p role="status" className="mt-3 flex items-center gap-2 text-sm text-dark-300">
              <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> Carregando configuração…
            </p>
          ) : support?.email || whatsappDigits || support?.url ? (
            <div className="mt-4 flex flex-wrap gap-2">
              {whatsappDigits && (
                <a href={`https://wa.me/${whatsappDigits}`} target="_blank" rel="noreferrer" className="dp-btn-success">
                  <MessageCircle aria-hidden="true" className="h-4 w-4" />
                  WhatsApp configurado
                </a>
              )}
              {support?.email && (
                <a href={`mailto:${support.email}`} className="dp-btn-ghost">
                  <Mail aria-hidden="true" className="h-4 w-4" />
                  {support.email}
                </a>
              )}
              {support?.url && (
                <a href={support.url.startsWith("https://") ? support.url : "#"} target="_blank" rel="noreferrer" className="dp-btn-ghost">
                  <LifeBuoy aria-hidden="true" className="h-4 w-4" />
                  URL de suporte
                </a>
              )}
            </div>
          ) : (
            <div className="dp-alert-warning mt-4">
              <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
              <p>
                Nenhum canal configurado no backend (SUPPORT_EMAIL / SUPPORT_WHATSAPP / SUPPORT_URL). O cliente vê
                um aviso para usar o contato da contratação.
              </p>
            </div>
          )}

          <dl className="mt-5 space-y-2 border-t border-white/10 pt-4 text-sm">
            <div className="flex justify-between gap-2">
              <dt className="text-dark-400">Pix manual</dt>
              <dd className={config?.pix_configured ? 'text-green-300' : 'text-amber-300'}>
                {config ? (config.pix_configured ? 'Configurado (PIX_KEY)' : 'Não configurado — cliente não recebe chave') : '—'}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-dark-400">Provedor</dt>
              <dd className="text-dark-100">{config?.provider_mode ? providerLabel(config.provider_mode) : '—'}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-dark-400">Gateway/streaming</dt>
              <dd className="text-dark-100">Não configurados (não fingimos que estão)</dd>
            </div>
          </dl>
        </div>

        <div className="dp-card p-5 sm:p-6">
          <h3 className="font-semibold text-white">Pendências de pagamento/aprovação</h3>
          {pending.length === 0 ? (
            <p className="mt-3 text-sm text-dark-300">Nenhum pedido aguardando pagamento ou aprovação agora.</p>
          ) : (
            <>
              <ul className="mt-3 space-y-2 text-sm">
                {pending.slice(0, 6).map((order) => (
                  <li key={order.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-dark-700/50 px-3.5 py-2.5">
                    <span className="min-w-0 break-all text-dark-100">
                      #{order.id} {order.customer_email ?? ''} · {order.plan_name ?? order.plan_code ?? ''}
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="text-dark-300">{formatBrl(Number(order.amount_brl ?? NaN))}</span>
                      <StatusPill status={order.status} />
                    </span>
                  </li>
                ))}
              </ul>
              {onOpenOrders && (
                <button type="button" onClick={onOpenOrders} className="dp-btn-primary mt-4">
                  Abrir pedidos para aprovar
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
