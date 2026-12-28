'use client';

import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { AlertTriangle, Ban, CalendarPlus, CheckCircle2, Loader2, RefreshCw, ShoppingBag, XCircle } from 'lucide-react';
import { EmptyState, StatusPill } from './farm-status';
import { normalizeOrder, type CustomerOrder } from './customer-sections';
import { API_URL } from '@/lib/api-url';
import { formatBrl } from '@/lib/plans';

/**
 * Contratos esperados (resiliente a 404 enquanto o backend não expõe):
 * - GET  /admin/orders
 * - POST /admin/orders/{id}/approve | /renew | /suspend | /reactivate | /cancel
 * - POST /admin/licenses/{id}/renew { days_valid }
 * - POST /admin/licenses/{id}/suspend | /reactivate
 */

interface AdminOrder extends CustomerOrder {
  customerEmail?: string;
}

function extractItems(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.orders)) return data.orders;
  if (Array.isArray(data?.data)) return data.data;
  return [];
}

export function AdminOrders({ adminToken, onChanged }: { adminToken: string | null; onChanged?: () => void }) {
  const [orders, setOrders] = useState<AdminOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const client = useCallback(
    () =>
      axios.create({
        baseURL: API_URL,
        timeout: 30000,
        headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
      }),
    [adminToken],
  );

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await client().get('/admin/orders', { params: { page: 1, page_size: 100 } });
      setOrders(
        extractItems(response.data).map((raw) => ({
          ...normalizeOrder(raw),
          customerEmail: raw?.customer_email ?? raw?.customer?.email ?? raw?.email,
        })),
      );
      setUnavailable(false);
    } catch (err: any) {
      if ([404, 405, 501].includes(err?.response?.status)) {
        setUnavailable(true);
        setOrders([]);
      } else {
        setError(err?.response?.data?.detail || 'Não foi possível carregar os pedidos.');
      }
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    load();
    // Polling curto: pagamento informado pelo cliente aparece sem F5.
    const timer = setInterval(() => load().catch(() => undefined), 5000);
    return () => clearInterval(timer);
  }, [load]);

  async function act(order: AdminOrder, action: 'approve' | 'cancel' | 'suspend' | 'reactivate' | 'renew') {
    const labels = {
      approve: 'aprovar e liberar a licença',
      cancel: 'cancelar/recusar',
      suspend: 'suspender',
      reactivate: 'reativar',
      renew: 'renovar',
    } as const;
    if (!confirm(`Confirma ${labels[action]} o pedido #${order.id} (${order.planLabel})?`)) return;
    setBusy(`${action}-${order.id}`);
    setError(null);
    setMessage(null);
    try {
      await client().post(`/admin/orders/${order.id}/${action}`);
      setMessage(`Pedido #${order.id}: ação “${labels[action]}” registrada.`);
      await load();
      onChanged?.();
    } catch (err: any) {
      setError(
        [404, 405, 501].includes(err?.response?.status)
          ? `A ação “${labels[action]}” ainda não está disponível na API neste ambiente.`
          : err?.response?.data?.detail || 'Não foi possível concluir a ação.',
      );
    } finally {
      setBusy(null);
    }
  }

  const pendingCount = orders.filter((order) =>
    ['awaiting_payment', 'pending_payment', 'pending', 'pending_approval', 'awaiting_approval', 'payment_reported'].includes(order.status),
  ).length;

  return (
    <section aria-labelledby="admin-orders-title" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="admin-orders-title" className="text-xl font-semibold text-white">
            Pedidos e assinaturas
          </h2>
          <p className="mt-0.5 text-sm text-dark-400">
            Pagamento é Pix manual: confira o comprovante/extrato antes de aprovar. {pendingCount} pedido(s)
            aguardando ação.
          </p>
        </div>
        <button type="button" onClick={load} disabled={loading} className="dp-btn-ghost">
          <RefreshCw aria-hidden="true" className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          Atualizar pedidos
        </button>
      </div>

      <div aria-live="polite" className="space-y-3">
        {message && (
          <div role="status" className="dp-alert-success">
            <CheckCircle2 aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{message}</p>
          </div>
        )}
        {error && (
          <div role="alert" className="dp-alert-error">
            <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>{error}</p>
          </div>
        )}
      </div>

      <div className="dp-card overflow-hidden">
        {loading ? (
          <div aria-busy="true" className="space-y-3 p-5">
            <p role="status" aria-live="polite" className="sr-only">
              Carregando pedidos…
            </p>
            {[...Array(3)].map((_, i) => (
              <div key={i} aria-hidden="true" className="h-16 animate-pulse rounded-xl bg-dark-700/70" />
            ))}
          </div>
        ) : unavailable ? (
          <EmptyState
            icon={ShoppingBag}
            title="API de pedidos ainda não disponível"
            description="O endpoint GET /admin/orders não respondeu neste ambiente. Quando o backend expuser pedidos, eles aparecem aqui com aprovar/recusar/suspender. Enquanto isso, licenças podem ser criadas manualmente na aba Licenças."
            action={
              <button type="button" onClick={load} className="dp-btn-ghost">
                <RefreshCw aria-hidden="true" className="h-4 w-4" />
                Tentar de novo
              </button>
            }
          />
        ) : orders.length === 0 ? (
          <EmptyState
            icon={ShoppingBag}
            title="Nenhum pedido ainda"
            description="Pedidos feitos pelos clientes no portal (assinatura/renovação via Pix manual) aparecem aqui para aprovação."
          />
        ) : (
          <ul className="divide-y divide-white/5">
            {orders.map((order) => {
              const canApprove = ['pending_payment', 'pending_approval', 'expired'].includes(order.status);
              return (
                <li key={String(order.id)} className="flex flex-col gap-3 p-4 sm:p-5 lg:flex-row lg:items-center lg:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold text-white">
                        Pedido #{order.id} · {order.planLabel}
                      </p>
                      <StatusPill status={order.status} />
                    </div>
                    <p className="mt-1 break-all text-sm text-dark-300">
                      {order.customerEmail || 'cliente não informado'} · {formatBrl(order.amountBrl)}
                      {order.maxDevices ? ` · ${order.maxDevices} aparelho(s)` : ''}
                      {order.createdAt
                        ? ` · ${new Date(order.createdAt).toLocaleString('pt-BR', {
                            day: '2-digit',
                            month: '2-digit',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}`
                        : ''}
                    </p>
                    {order.paymentReference && (
                      <p className="mt-1 text-xs text-dark-400">Referência Pix: {order.paymentReference}</p>
                    )}
                    {order.periodEnd && (
                      <p className="mt-1 text-xs text-dark-400">
                        Vigência até {new Date(order.periodEnd).toLocaleDateString('pt-BR')}
                        {typeof order.daysRemaining === 'number' && order.status === 'active' ? ` · ${order.daysRemaining} dia(s) restantes` : ''}
                      </p>
                    )}
                    {order.paymentReportedAt && (
                      <p className="mt-1 text-sm text-blue-300">
                        Pagamento informado em {new Date(order.paymentReportedAt).toLocaleString('pt-BR')} — confira o Pix antes de aprovar.
                      </p>
                    )}
                    {order.proofText && (
                      <blockquote className="mt-2 rounded-lg bg-dark-800 px-3 py-2 text-sm text-dark-200">
                        Comprovante/observação do cliente: {order.proofText}
                      </blockquote>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {canApprove && (
                      <>
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() => act(order, 'approve')}
                          className="dp-btn-success min-h-0 px-3 py-2"
                          aria-label={`Aprovar pedido ${order.id}`}
                        >
                          {busy === `approve-${order.id}` ? (
                            <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
                          ) : (
                            <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
                          )}
                          Aprovar
                        </button>
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() => act(order, 'cancel')}
                          className="dp-btn-danger min-h-0 px-3 py-2"
                          aria-label={`Cancelar/recusar pedido ${order.id}`}
                        >
                          <XCircle aria-hidden="true" className="h-4 w-4" />
                          Cancelar
                        </button>
                      </>
                    )}
                    {['active', 'suspended', 'expired'].includes(order.status) && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => act(order, 'renew')}
                        className="dp-btn-ghost min-h-0 px-3 py-2"
                        aria-label={`Renovar pedido ${order.id}`}
                      >
                        <CalendarPlus aria-hidden="true" className="h-4 w-4" />
                        Renovar
                      </button>
                    )}
                    {order.status === 'active' && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => act(order, 'suspend')}
                        className="dp-btn-danger min-h-0 px-3 py-2"
                        aria-label={`Suspender assinatura do pedido ${order.id}`}
                      >
                        <Ban aria-hidden="true" className="h-4 w-4" />
                        Suspender
                      </button>
                    )}
                    {order.status === 'suspended' && (
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => act(order, 'reactivate')}
                        className="dp-btn-success min-h-0 px-3 py-2"
                        aria-label={`Reativar assinatura do pedido ${order.id}`}
                      >
                        <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
                        Reativar
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
