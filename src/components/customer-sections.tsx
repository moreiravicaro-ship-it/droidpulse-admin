'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Copy,
  CreditCard,
  LifeBuoy,
  Loader2,
  Mail,
  MessageCircle,
  QrCode,
  RefreshCw,
  ShoppingBag,
  UserRound,
} from 'lucide-react';
import { EmptyState, StatusPill } from './farm-status';
import { API_URL, PIX_INSTRUCTIONS, PIX_KEY, SUPPORT_EMAIL, SUPPORT_WHATSAPP } from '@/lib/api-url';
import { FALLBACK_PLANS, formatBrl, normalizePlans, type Plan } from '@/lib/plans';

/**
 * Contratos REST esperados do backend (tratados de forma resiliente — 404
 * vira aviso na tela, nunca quebra o portal):
 * - GET    /plans
 * - GET    /customer/orders
 * - POST   /customer/orders { plan_code }
 * - POST   /customer/orders/{id}/report-payment { proof_text }
 * - POST   /customer/orders/{id}/cancel
 * - PATCH  /customer/profile { name, phone }
 * - POST   /customer/change-password { current_password, new_password }
 * - POST   /customer/forgot-password { email }
 * - POST   /customer/reset-password { token, new_password }
 * Pedido esperado: { id, status, plan_slug|plan_name, amount_brl,
 *   max_devices, created_at, payment?: { pix_key, instructions },
 *   pix_key?, payment_instructions?, license_key? }
 */

export interface CustomerOrder {
  id: number | string;
  status: string;
  planLabel: string;
  amountBrl: number | null;
  maxDevices: number | null;
  createdAt?: string;
  pixKey?: string;
  pixCopyPaste?: string;
  paymentReference?: string;
  recipientName?: string;
  instructions?: string;
  licenseKey?: string;
  proofText?: string;
  paymentReportedAt?: string;
  periodEnd?: string;
  daysRemaining?: number;
  cancelAtPeriodEnd?: boolean;
  receipt?: { receipt_number: string; issued_at?: string; supplier?: { name: string; email: string; whatsapp: string }; note?: string } | null;
  renewalNotice?: { level: string; message?: string | null } | null;
}

export function normalizeOrder(raw: any): CustomerOrder {
  const payment = raw?.payment ?? {};
  return {
    id: raw?.id ?? raw?.order_id ?? '—',
    status: String(raw?.status ?? 'pending'),
    planLabel: String(raw?.plan_name ?? raw?.plan?.name ?? raw?.plan_code ?? raw?.plan_slug ?? raw?.plan ?? 'Plano'),
    amountBrl: Number.isFinite(Number(raw?.amount_brl ?? raw?.amount ?? raw?.price_brl ?? raw?.total ?? (raw?.amount_cents ? raw.amount_cents / 100 : NaN)))
      ? Number(raw?.amount_brl ?? raw?.amount ?? raw?.price_brl ?? raw?.total ?? (raw?.amount_cents ? raw.amount_cents / 100 : NaN))
      : null,
    maxDevices: Number.isFinite(Number(raw?.max_devices ?? raw?.devices))
      ? Number(raw?.max_devices ?? raw?.devices)
      : null,
    createdAt: raw?.created_at,
    pixKey: payment.pix_key || raw?.pix_key || undefined,
    pixCopyPaste: payment.pix_copy_paste || undefined,
    paymentReference: payment.payment_reference || raw?.payment_reference || undefined,
    recipientName: payment.recipient_name || undefined,
    instructions: Array.isArray(payment.instructions)
      ? payment.instructions.join('\n')
      : payment.instructions || raw?.payment_instructions || raw?.instructions || undefined,
    licenseKey: raw?.license_key || undefined,
    proofText: raw?.payment_proof_text || undefined,
    paymentReportedAt: raw?.payment_reported_at || undefined,
    periodEnd: raw?.current_period_end || undefined,
    daysRemaining: typeof raw?.days_remaining === 'number' ? raw.days_remaining : undefined,
    cancelAtPeriodEnd: Boolean(raw?.cancel_at_period_end),
    receipt: raw?.receipt || null,
    renewalNotice: raw?.renewal_notice || null,
  };
}

function extractItems(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.orders)) return data.orders;
  if (Array.isArray(data?.data)) return data.data;
  return [];
}

function errorText(error: any, fallback: string) {
  return error?.response?.data?.detail || fallback;
}

function isUnavailable(error: any) {
  return [404, 405, 501].includes(error?.response?.status);
}

export function UsageCards({
  devicesTotal,
  devicesRunning,
  tasksTotal,
  tasksCompleted,
  tasksQueued,
  dataMb,
}: {
  devicesTotal: number;
  devicesRunning: number;
  tasksTotal: number;
  tasksCompleted: number;
  tasksQueued: number;
  dataMb: number | null;
}) {
  const cards = [
    { label: 'Aparelhos', value: `${devicesRunning}/${devicesTotal}`, detail: 'rodando agora / total' },
    { label: 'Tarefas enviadas', value: String(tasksTotal), detail: `${tasksCompleted} concluída(s)` },
    { label: 'Na fila agora', value: String(tasksQueued), detail: 'aguardando ou executando' },
    {
      label: 'Dados registrados',
      value: dataMb === null ? '—' : `${dataMb.toFixed(1)} MB`,
      detail: dataMb === null ? 'sem medição neste ambiente' : 'soma dos seus aparelhos',
    },
  ];
  return (
    <section aria-labelledby="customer-usage-title">
      <h2 id="customer-usage-title" className="mb-4 flex items-center gap-2 text-lg font-semibold text-white">
        <BarChart3 aria-hidden="true" className="h-5 w-5 text-primary-300" />
        Meu uso
      </h2>
      <ul className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        {cards.map((card) => (
          <li key={card.label} className="dp-card p-4 sm:p-5">
            <p className="text-xs font-medium uppercase tracking-wide text-dark-400">{card.label}</p>
            <p className="mt-2 text-2xl font-bold text-white">{card.value}</p>
            <p className="mt-1 text-xs text-dark-400">{card.detail}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function OrdersSection({
  token,
  initialPlanSlug,
  onChanged,
}: {
  token: string;
  initialPlanSlug?: string | null;
  onChanged?: () => void;
}) {
  const [plans, setPlans] = useState<Plan[]>(FALLBACK_PLANS);
  const [planSlug, setPlanSlug] = useState(initialPlanSlug || 'pro');
  const [orders, setOrders] = useState<CustomerOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [proofByOrder, setProofByOrder] = useState<Record<string, string>>({});

  const client = useCallback(
    () => axios.create({ baseURL: API_URL, timeout: 30000, headers: {} }),
    [token],
  );

  const loadOrders = useCallback(async () => {
    try {
      const response = await client().get('/customer/orders');
      setOrders(extractItems(response.data).map(normalizeOrder));
      setUnavailable(false);
    } catch (err: any) {
      if (isUnavailable(err)) setUnavailable(true);
      else setError(errorText(err, 'Não foi possível carregar seus pedidos.'));
    } finally {
      setLoading(false);
    }
  }, [client]);

  useEffect(() => {
    loadOrders();
    axios
      .get(`${API_URL}/plans`, { timeout: 10000 })
      .then((response) => {
        const normalized = normalizePlans(response.data);
        if (normalized) setPlans(normalized);
      })
      .catch(() => undefined);
  }, [loadOrders]);

  useEffect(() => {
    if (initialPlanSlug) setPlanSlug(initialPlanSlug);
  }, [initialPlanSlug]);

  // Polling curto: aprovação/suspensão feita pelo admin reflete aqui sem F5.
  useEffect(() => {
    const timer = setInterval(() => {
      loadOrders().catch(() => undefined);
    }, 5000);
    return () => clearInterval(timer);
  }, [loadOrders]);

  const selectedPlan = plans.find((plan) => plan.slug === planSlug) ?? plans[0];

  async function createOrder(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedPlan) return;
    setBusy('create');
    setError(null);
    setMessage(null);
    try {
      const response = await client().post('/customer/orders', {
        plan_code: selectedPlan.slug,
      });
      const order = normalizeOrder(response.data?.order ?? response.data);
      setOrders((current) => [order, ...current.filter((item) => item.id !== order.id)]);
      setUnavailable(false);
      setMessage(
        `Pedido #${order.id} criado (${selectedPlan.name}, ${formatBrl(order.amountBrl ?? selectedPlan.priceBrl)}). ` +
          'Pague via Pix seguindo as instruções do pedido e depois avise o pagamento aqui.',
      );
      onChanged?.();
    } catch (err: any) {
      setError(
        isUnavailable(err)
          ? 'Os pedidos online ainda não foram habilitados neste ambiente. Fale com o suporte para assinar manualmente.'
          : errorText(err, 'Não foi possível criar o pedido. Tente de novo.'),
      );
    } finally {
      setBusy(null);
    }
  }

  async function notifyPayment(order: CustomerOrder) {
    setBusy(`notify-${order.id}`);
    setError(null);
    setMessage(null);
    try {
      await client().post(`/customer/orders/${order.id}/report-payment`, {
        proof_text: proofByOrder[String(order.id)]?.trim() || undefined,
      });
      setMessage(
        `Pagamento do pedido #${order.id} informado. O administrador vai conferir o Pix e aprovar manualmente — a licença é liberada após a aprovação.`,
      );
      await loadOrders();
      onChanged?.();
    } catch (err: any) {
      setError(
        isUnavailable(err)
          ? 'Não foi possível avisar pelo portal neste ambiente. Envie o comprovante pelo canal de suporte abaixo, citando o número do pedido.'
          : errorText(err, 'Não foi possível informar o pagamento. Tente de novo.'),
      );
    } finally {
      setBusy(null);
    }
  }

  async function cancelOrder(order: CustomerOrder) {
    const active = ['active', 'suspended'].includes(order.status);
    const prompt = active
      ? `Cancelar a assinatura ${order.planLabel}? O acesso continua até o fim do período já pago${order.periodEnd ? ` (${new Date(order.periodEnd).toLocaleDateString('pt-BR')})` : ''} e não haverá renovação.`
      : `Cancelar o pedido #${order.id} (${order.planLabel})?`;
    if (!confirm(prompt)) return;
    setBusy(`cancel-${order.id}`);
    setError(null);
    setMessage(null);
    try {
      const response = await client().post(`/customer/orders/${order.id}/cancel`);
      setMessage(response.data?.message || `Pedido #${order.id} cancelado.`);
      await loadOrders();
      onChanged?.();
    } catch (err: any) {
      setError(errorText(err, 'Não foi possível cancelar o pedido.'));
    } finally {
      setBusy(null);
    }
  }

  async function copyPixKey(key: string) {
    try {
      await navigator.clipboard.writeText(key);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      setError('Não foi possível copiar automaticamente. Selecione a chave e copie manualmente.');
    }
  }

  return (
    <section id="pedidos" aria-labelledby="customer-orders-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
      <h2 id="customer-orders-title" className="flex items-center gap-2 text-lg font-semibold text-white">
        <ShoppingBag aria-hidden="true" className="h-5 w-5 text-primary-300" />
        Assinatura e pedidos
      </h2>
      <p className="mt-1 text-sm leading-relaxed text-dark-400">
        Escolha um plano para gerar um pedido. O pagamento é <strong className="text-dark-200">Pix manual</strong>{' '}
        (sem gateway): você paga, avisa aqui e o administrador aprova para liberar a licença.{' '}
        <Link href="/planos" className="font-medium text-primary-300 underline-offset-4 hover:underline">
          Comparar planos
        </Link>
      </p>

      <div aria-live="polite" className="mt-4 space-y-3">
        {unavailable && (
          <div className="dp-alert-warning">
            <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
            <p>
              Os pedidos online ainda não estão habilitados neste ambiente (a API de pedidos não respondeu). Você
              ainda pode tentar criar um pedido ou falar com o suporte para assinar manualmente.
            </p>
          </div>
        )}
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

      <form onSubmit={createOrder} className="mt-5 grid gap-4 md:grid-cols-[1fr_auto] md:items-end" aria-busy={busy === 'create'}>
        <div>
          <label htmlFor="order-plan" className="dp-label">
            Plano desejado
          </label>
          <select
            id="order-plan"
            className="dp-input"
            value={planSlug}
            onChange={(e) => setPlanSlug(e.target.value)}
            disabled={busy !== null}
          >
            {plans.map((plan) => (
              <option key={plan.slug} value={plan.slug}>
                {plan.name} — {formatBrl(plan.priceBrl)}/mês · {plan.maxDevices} aparelho(s)
              </option>
            ))}
          </select>
          {selectedPlan && selectedPlan.maxDevices > 5 && (
            <p className="mt-1.5 text-xs leading-relaxed text-amber-300">
              Atenção: {selectedPlan.maxDevices} aparelhos estão acima da capacidade estimada atual da farm
              (3–4 TikTok simultâneos ou até 5 apps leves); o excedente trabalha em fila/rotação.
            </p>
          )}
        </div>
        <button type="submit" disabled={busy !== null || !selectedPlan} className="dp-btn-primary py-3">
          {busy === 'create' ? (
            <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />
          ) : (
            <CreditCard aria-hidden="true" className="h-4 w-4" />
          )}
          {busy === 'create' ? 'Criando pedido…' : 'Fazer pedido'}
        </button>
      </form>

      <div className="mt-6 border-t border-white/10 pt-5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-semibold text-white">Meus pedidos</h3>
          <button
            type="button"
            onClick={() => {
              setLoading(true);
              loadOrders();
            }}
            disabled={loading}
            className="dp-btn-ghost min-h-0 px-3 py-2"
          >
            <RefreshCw aria-hidden="true" className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Atualizar
          </button>
        </div>

        {loading ? (
          <p role="status" aria-live="polite" className="mt-4 flex items-center gap-2 text-sm text-dark-300">
            <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> Carregando pedidos…
          </p>
        ) : orders.length === 0 ? (
          <EmptyState
            icon={ShoppingBag}
            title="Nenhum pedido ainda"
            description="Quando você assinar ou renovar um plano, o pedido e as instruções de Pix aparecem aqui."
          />
        ) : (
          <ul className="mt-4 space-y-3">
            {orders.map((order) => {
              const pixKey = order.pixKey || PIX_KEY;
              const instructions = order.instructions || PIX_INSTRUCTIONS;
              const awaitingPayment = ['awaiting_payment', 'pending_payment', 'pending', 'pending_approval'].includes(order.status);
              return (
                <li key={String(order.id)} className="rounded-xl bg-dark-700/50 p-4 ring-1 ring-inset ring-white/5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium text-white">
                      Pedido #{order.id} · {order.planLabel}
                      {order.maxDevices ? (
                        <span className="text-sm font-normal text-dark-400"> · {order.maxDevices} aparelho(s)</span>
                      ) : null}
                    </p>
                    <StatusPill status={order.status} />
                  </div>
                  <p className="mt-1.5 text-sm text-dark-300">
                    {formatBrl(order.amountBrl)}
                    {order.createdAt
                      ? ` · criado em ${new Date(order.createdAt).toLocaleString('pt-BR', {
                          day: '2-digit',
                          month: '2-digit',
                          year: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}`
                      : ''}
                    {order.periodEnd
                      ? ` · vigência até ${new Date(order.periodEnd).toLocaleDateString('pt-BR')}${typeof order.daysRemaining === 'number' && order.status === 'active' ? ` (${order.daysRemaining} dia(s))` : ''}`
                      : ''}
                    {order.paymentReference ? ` · referência ${order.paymentReference}` : ''}
                  </p>

                  {awaitingPayment && (
                    <div className="mt-3 rounded-xl border border-green-500/25 bg-green-500/5 p-4">
                      <p className="flex items-center gap-2 text-sm font-semibold text-green-200">
                        <QrCode aria-hidden="true" className="h-4 w-4" />
                        Pague via Pix (manual) e avise aqui
                      </p>
                      {instructions ? (
                        <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-dark-200">{instructions}</p>
                      ) : (
                        <p className="mt-2 text-sm leading-relaxed text-dark-300">
                          As instruções de Pix ainda não foram configuradas neste ambiente. Peça a chave ao suporte
                          citando o pedido #{order.id} — não pague para chaves de terceiros.
                        </p>
                      )}
                      {pixKey && (
                        <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                          <code className="break-all rounded-lg bg-dark-800 px-3 py-2 font-mono text-sm text-dark-100">
                            {pixKey}
                          </code>
                          <button type="button" onClick={() => copyPixKey(pixKey)} className="dp-btn-ghost min-h-0 flex-shrink-0 px-3 py-2">
                            <Copy aria-hidden="true" className="h-4 w-4" />
                            {copied ? 'Copiada!' : 'Copiar chave Pix'}
                          </button>
                        </div>
                      )}
                      {order.pixCopyPaste && (
                        <div className="mt-3">
                          <p className="text-xs font-medium uppercase tracking-wide text-dark-400">Pix copia e cola</p>
                          <div className="mt-1.5 flex flex-col gap-2 sm:flex-row sm:items-start">
                            <code className="break-all rounded-lg bg-dark-800 px-3 py-2 font-mono text-xs text-dark-100">
                              {order.pixCopyPaste}
                            </code>
                            <button type="button" onClick={() => copyPixKey(order.pixCopyPaste!)} className="dp-btn-ghost min-h-0 flex-shrink-0 px-3 py-2">
                              <Copy aria-hidden="true" className="h-4 w-4" />
                              Copiar código
                            </button>
                          </div>
                          {order.recipientName && (
                            <p className="mt-1.5 text-xs text-dark-400">Recebedor: {order.recipientName}</p>
                          )}
                        </div>
                      )}
                      <div className="mt-4">
                        <label htmlFor={`proof-${order.id}`} className="dp-label">
                          Comprovante / observação do pagamento (opcional)
                        </label>
                        <textarea
                          id={`proof-${order.id}`}
                          className="dp-input"
                          rows={2}
                          placeholder="Ex.: paguei hoje às 14h, referência do comprovante…"
                          value={proofByOrder[String(order.id)] ?? ''}
                          onChange={(e) => setProofByOrder((current) => ({ ...current, [String(order.id)]: e.target.value }))}
                          disabled={busy !== null}
                        />
                      </div>
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => notifyPayment(order)}
                        className="dp-btn-success mt-4"
                      >
                        {busy === `notify-${order.id}` && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
                        Já paguei — avisar o administrador
                      </button>
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={() => cancelOrder(order)}
                        className="dp-btn-danger ml-2 mt-4"
                      >
                        Cancelar pedido
                      </button>
                    </div>
                  )}

                  {['pending_approval', 'awaiting_approval', 'payment_reported'].includes(order.status) && (
                    <>
                      <p className="mt-3 text-sm leading-relaxed text-dark-300">
                        Pagamento informado. Aguardando a conferência e aprovação manual do administrador; a licença é
                        liberada em seguida.
                      </p>
                      <button type="button" disabled={busy !== null} onClick={() => cancelOrder(order)} className="dp-btn-danger mt-3">
                        Cancelar pedido
                      </button>
                    </>
                  )}
                  {order.status === 'active' && (
                    <>
                      <p className="mt-3 text-sm leading-relaxed text-green-200">
                        Assinatura ativa{order.periodEnd ? ` até ${new Date(order.periodEnd).toLocaleDateString('pt-BR')}` : ''}.
                        Licença e aparelhos estão liberados nas seções acima.
                      </p>
                      {order.cancelAtPeriodEnd ? (
                        <p className="mt-2 text-sm text-amber-300">
                          Cancelamento agendado: o acesso termina no fim do período atual e não haverá renovação.
                        </p>
                      ) : (
                        <button type="button" disabled={busy !== null} onClick={() => cancelOrder(order)} className="dp-btn-danger mt-3">
                          Cancelar assinatura
                        </button>
                      )}
                    </>
                  )}
                  {order.status === 'approved' && (
                    <p className="mt-3 text-sm leading-relaxed text-green-200">
                      Pedido aprovado.
                      {order.licenseKey
                        ? ' Sua chave de licença está abaixo — ative-a na seção de licença se os aparelhos ainda não apareceram.'
                        : ' Sua licença/aparelhos devem aparecer nas seções acima.'}
                    </p>
                  )}
                  {order.licenseKey && (
                    <code className="mt-2 block break-all rounded-lg bg-dark-800 px-3 py-2 font-mono text-sm text-green-300">
                      {order.licenseKey}
                    </code>
                  )}
                  {order.renewalNotice?.message && (
                    <p role="status" className="mt-3 rounded-xl border border-amber-500/25 bg-amber-500/5 p-3 text-sm text-amber-200">
                      {order.renewalNotice.message}
                    </p>
                  )}
                  {order.receipt && (
                    <div className="mt-3 rounded-xl bg-dark-800/70 p-3 text-sm text-dark-200">
                      <p className="font-semibold text-white">Comprovante {order.receipt.receipt_number}</p>
                      <p className="mt-1">
                        {order.planLabel} · {formatBrl(order.amountBrl)} · Pix manual conferido
                        {order.receipt.issued_at ? ` · emitido em ${new Date(order.receipt.issued_at).toLocaleDateString('pt-BR')}` : ''}
                        {order.periodEnd ? ` · vigência até ${new Date(order.periodEnd).toLocaleDateString('pt-BR')}` : ''}
                      </p>
                      <p className="mt-1 text-dark-400">
                        {order.receipt.supplier?.name} · {order.receipt.supplier?.email} · WhatsApp {order.receipt.supplier?.whatsapp}
                      </p>
                      {order.receipt.note && <p className="mt-1 text-xs text-dark-400">{order.receipt.note}</p>}
                    </div>
                  )}
                  {order.status === 'cancelled' && (
                    <p className="mt-3 text-sm text-dark-300">Pedido cancelado. Você pode fazer um novo pedido quando quiser.</p>
                  )}
                  {order.status === 'expired' && (
                    <p className="mt-3 text-sm text-amber-300">Assinatura vencida. Faça um novo pedido para renovar.</p>
                  )}
                  {order.status === 'rejected' && (
                    <p className="mt-3 text-sm text-red-300">
                      Pedido recusado. Fale com o suporte para entender o motivo antes de pagar novamente.
                    </p>
                  )}
                  {order.status === 'suspended' && (
                    <>
                      <p className="mt-3 text-sm text-red-300">
                        Assinatura suspensa. Fale com o suporte para regularizar.
                      </p>
                      {!order.cancelAtPeriodEnd && (
                        <button type="button" disabled={busy !== null} onClick={() => cancelOrder(order)} className="dp-btn-danger mt-3">
                          Cancelar assinatura
                        </button>
                      )}
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

export function ProfileSection({
  token,
  email,
  initialName,
  initialPhone,
  onNameChanged,
  onTokenChanged,
}: {
  token: string;
  email: string;
  initialName?: string;
  initialPhone?: string;
  onNameChanged?: () => void;
  onTokenChanged?: (token: string) => void;
}) {
  const [name, setName] = useState(initialName ?? '');
  const [phone, setPhone] = useState(initialPhone ?? '');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [totpEnabled, setTotpEnabled] = useState<boolean | null>(null);
  const [emailVerified, setEmailVerified] = useState<boolean | null>(null);
  const [totpSecret, setTotpSecret] = useState('');
  const [totpUri, setTotpUri] = useState('');
  const [securityPassword, setSecurityPassword] = useState('');
  const [totpCodeInput, setTotpCodeInput] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [emailCode, setEmailCode] = useState('');
  const [deletePassword, setDeletePassword] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState('');

  const client = useCallback(
    () => axios.create({ baseURL: API_URL, timeout: 30000, headers: {} }),
    [token],
  );

  useEffect(() => {
    client()
      .get('/customer/profile')
      .then((r) => {
        setTotpEnabled(Boolean(r.data?.customer?.totp_enabled));
        setEmailVerified(Boolean(r.data?.customer?.email_verified));
      })
      .catch(() => undefined);
  }, [client]);

  async function runSecurity(key: string, action: () => Promise<void>, fallback: string) {
    setBusy(key); setError(null); setMessage(null);
    try { await action(); } catch (err: any) { setError(errorText(err, fallback)); } finally { setBusy(null); }
  }

  const setup2fa = () => runSecurity('2fa-setup', async () => {
    const r = await client().post('/customer/2fa/setup');
    setTotpSecret(r.data?.secret || ''); setTotpUri(r.data?.otpauth_uri || '');
    setMessage('Adicione a chave ao seu autenticador (Google Authenticator, Authy etc.), guarde-a fora do portal e confirme abaixo com sua senha + código de 6 dígitos.');
  }, 'Não foi possível iniciar a ativação do 2FA.');

  const confirm2fa = () => runSecurity('2fa-confirm', async () => {
    const r = await client().post('/customer/2fa/confirm', { password: securityPassword, code: totpCodeInput });
    if (r.data?.access_token) onTokenChanged?.(r.data.access_token);
    setRecoveryCodes(Array.isArray(r.data?.recovery_codes) ? r.data.recovery_codes : []);
    setTotpEnabled(true); setTotpSecret(''); setTotpUri(''); setSecurityPassword(''); setTotpCodeInput('');
    setMessage('2FA ativado. Guarde os códigos de recuperação abaixo em local seguro e offline (papel ou cofre de senhas). Eles não serão exibidos novamente.');
  }, 'Senha ou código 2FA inválido.');

  const disable2fa = () => runSecurity('2fa-disable', async () => {
    const r = await client().post('/customer/2fa/disable', { password: securityPassword, code: totpCodeInput });
    if (r.data?.access_token) onTokenChanged?.(r.data.access_token);
    setTotpEnabled(false); setRecoveryCodes([]); setSecurityPassword(''); setTotpCodeInput('');
    setMessage('2FA desativado.');
  }, 'Senha ou código 2FA inválido.');

  const requestEmailVerification = () => runSecurity('email-verify', async () => {
    const r = await client().post('/customer/email-verification/request');
    if (r.data?.email_verified) setEmailVerified(true);
    setMessage(r.data?.message || 'Solicitação registrada.');
  }, 'Não foi possível solicitar a verificação de e-mail.');

  const confirmEmailVerification = () => runSecurity('email-confirm', async () => {
    await client().post('/customer/email-verification/confirm', { code: emailCode });
    setEmailVerified(true); setEmailCode(''); setMessage('E-mail verificado.');
  }, 'Código inválido ou expirado.');

  const exportData = () => runSecurity('export', async () => {
    const r = await client().get('/customer/data-export');
    const blob = new Blob([JSON.stringify(r.data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'droidpulse-meus-dados.json'; a.click();
    URL.revokeObjectURL(url);
    setMessage('Arquivo com seus dados baixado (JSON).');
  }, 'Não foi possível exportar seus dados.');

  const deleteAccount = () => {
    if (!confirm('Excluir sua conta e dados pessoais? Esta ação não pode ser desfeita.')) return;
    void runSecurity('delete', async () => {
      const r = await client().delete('/customer/account', { data: { password: deletePassword, confirm: deleteConfirm } });
      setMessage(r.data?.message || 'Conta excluída. Você será desconectado.');
      setTimeout(() => window.location.reload(), 1500);
    }, 'Não foi possível excluir a conta. Confira a senha e se não há assinatura ativa.');
  };

  async function saveProfile(event: React.FormEvent) {
    event.preventDefault();
    setBusy('profile');
    setError(null);
    setMessage(null);
    try {
      await client().patch('/customer/profile', { name: name.trim(), phone: phone.trim() });
      setMessage('Perfil atualizado.');
      onNameChanged?.();
    } catch (err: any) {
      setError(
        isUnavailable(err)
          ? 'A edição de perfil ainda não foi habilitada neste ambiente.'
          : errorText(err, 'Não foi possível salvar o perfil.'),
      );
    } finally {
      setBusy(null);
    }
  }

  async function changePassword(event: React.FormEvent) {
    event.preventDefault();
    setBusy('password');
    setError(null);
    setMessage(null);
    try {
      const response = await client().post('/customer/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      if (response.data?.access_token) onTokenChanged?.(response.data.access_token);
      setCurrentPassword('');
      setNewPassword('');
      setMessage('Senha alterada com sucesso. Use a nova senha no próximo acesso.');
    } catch (err: any) {
      setError(
        isUnavailable(err)
          ? 'A troca de senha pelo portal ainda não foi habilitada neste ambiente. Fale com o suporte.'
          : errorText(err, 'Não foi possível trocar a senha. Confira a senha atual.'),
      );
    } finally {
      setBusy(null);
    }
  }

  return (
    <section id="perfil" aria-labelledby="customer-profile-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
      <h2 id="customer-profile-title" className="flex items-center gap-2 text-lg font-semibold text-white">
        <UserRound aria-hidden="true" className="h-5 w-5 text-primary-300" />
        Perfil e configurações
      </h2>

      <div aria-live="polite" className="mt-4 space-y-3">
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

      <div className="mt-5 grid gap-6 md:grid-cols-2">
        <form onSubmit={saveProfile} className="space-y-4" aria-busy={busy === 'profile'}>
          <div>
            <label htmlFor="profile-email" className="dp-label">
              E-mail da conta
            </label>
            <input id="profile-email" className="dp-input" type="email" value={email} readOnly aria-describedby="profile-email-hint" />
            <p id="profile-email-hint" className="mt-1.5 text-xs text-dark-400">
              O e-mail é o identificador da licença e não é alterado por aqui.
            </p>
          </div>
          <div>
            <label htmlFor="profile-name" className="dp-label">
              Nome
            </label>
            <input
              id="profile-name"
              className="dp-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="name"
              disabled={busy !== null}
            />
          </div>
          <div>
            <label htmlFor="profile-phone" className="dp-label">
              Telefone / WhatsApp
            </label>
            <input
              id="profile-phone"
              className="dp-input"
              type="tel"
              placeholder="(11) 99999-9999"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              autoComplete="tel"
              disabled={busy !== null}
            />
          </div>
          <button type="submit" disabled={busy !== null} className="dp-btn-primary">
            {busy === 'profile' && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
            Salvar perfil
          </button>
        </form>

        <form onSubmit={changePassword} className="space-y-4" aria-busy={busy === 'password'}>
          <div>
            <label htmlFor="profile-current-password" className="dp-label">
              Senha atual
            </label>
            <input
              id="profile-current-password"
              className="dp-input"
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              autoComplete="current-password"
              disabled={busy !== null}
            />
          </div>
          <div>
            <label htmlFor="profile-new-password" className="dp-label">
              Nova senha
            </label>
            <input
              id="profile-new-password"
              className="dp-input"
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              aria-describedby="profile-password-hint"
              disabled={busy !== null}
            />
            <p id="profile-password-hint" className="mt-1.5 text-xs text-dark-400">
              Mínimo de 8 caracteres.
            </p>
          </div>
          <button type="submit" disabled={busy !== null || !currentPassword || newPassword.length < 8} className="dp-btn-ghost">
            {busy === 'password' && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
            Trocar senha
          </button>
        </form>
      </div>

      <div className="mt-8 space-y-6 border-t border-white/10 pt-6">
        <div>
          <h3 className="font-semibold text-white">Segurança da conta</h3>
          <p className="mt-1 text-sm text-dark-400">
            E-mail: {emailVerified === null ? '…' : emailVerified ? 'verificado ✓' : 'ainda não verificado'} · 2FA:{' '}
            {totpEnabled === null ? '…' : totpEnabled ? 'ativado ✓' : 'desativado'}
          </p>
          {!emailVerified && (
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <button type="button" disabled={busy !== null} onClick={requestEmailVerification} className="dp-btn-ghost">
                Verificar meu e-mail
              </button>
              <div>
                <label htmlFor="email-code" className="dp-label">Código recebido (se enviado por e-mail)</label>
                <input id="email-code" className="dp-input" inputMode="numeric" maxLength={6} value={emailCode} onChange={(e) => setEmailCode(e.target.value.replace(/\D/g, ''))} placeholder="000000" />
              </div>
              <button type="button" disabled={busy !== null || emailCode.length !== 6} onClick={confirmEmailVerification} className="dp-btn-ghost">
                Confirmar código
              </button>
            </div>
          )}
        </div>

        <div>
          <h3 className="font-semibold text-white">Autenticação em duas etapas (2FA)</h3>
          <p className="mt-1 text-sm leading-relaxed text-dark-400">
            Use um aplicativo autenticador. Guarde a chave e os códigos de recuperação <strong>offline</strong> (papel ou
            cofre de senhas) — nunca compartilhe com ninguém, nem com o suporte.
          </p>
          {totpSecret && (
            <div className="mt-3 rounded-lg bg-dark-800 p-3 text-sm">
              <p className="text-dark-300">Chave manual (digite no autenticador):</p>
              <code className="mt-1 block break-all font-mono text-green-300">{totpSecret}</code>
              {totpUri && <p className="mt-2 break-all text-xs text-dark-400">{totpUri}</p>}
            </div>
          )}
          {recoveryCodes.length > 0 && (
            <div className="mt-3 rounded-lg bg-dark-800 p-3 text-sm" role="alert">
              <p className="font-medium text-amber-300">Códigos de recuperação — guarde agora, offline:</p>
              <ul className="mt-2 grid grid-cols-2 gap-1 font-mono text-green-300">
                {recoveryCodes.map((code) => (<li key={code}>{code}</li>))}
              </ul>
            </div>
          )}
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="security-password" className="dp-label">Sua senha</label>
              <input id="security-password" className="dp-input" type="password" autoComplete="current-password" value={securityPassword} onChange={(e) => setSecurityPassword(e.target.value)} />
            </div>
            <div>
              <label htmlFor="security-totp" className="dp-label">Código do autenticador (6 dígitos)</label>
              <input id="security-totp" className="dp-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={totpCodeInput} onChange={(e) => setTotpCodeInput(e.target.value.replace(/\D/g, ''))} placeholder="000000" />
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {!totpEnabled && !totpSecret && (
              <button type="button" disabled={busy !== null} onClick={setup2fa} className="dp-btn-primary">Ativar 2FA</button>
            )}
            {!totpEnabled && totpSecret && (
              <button type="button" disabled={busy !== null || !securityPassword || totpCodeInput.length !== 6} onClick={confirm2fa} className="dp-btn-primary">
                Confirmar ativação do 2FA
              </button>
            )}
            {totpEnabled && (
              <button type="button" disabled={busy !== null || !securityPassword || totpCodeInput.length !== 6} onClick={disable2fa} className="dp-btn-danger">
                Desativar 2FA
              </button>
            )}
          </div>
        </div>

        <div>
          <h3 className="font-semibold text-white">Meus dados (LGPD)</h3>
          <p className="mt-1 text-sm text-dark-400">Baixe uma cópia dos seus dados ou exclua sua conta. A exclusão remove/anonimiza dados pessoais, ressalvados registros que a lei exige reter.</p>
          <button type="button" disabled={busy !== null} onClick={exportData} className="dp-btn-ghost mt-3">
            Exportar meus dados (JSON)
          </button>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="delete-password" className="dp-label">Senha para excluir a conta</label>
              <input id="delete-password" className="dp-input" type="password" autoComplete="current-password" value={deletePassword} onChange={(e) => setDeletePassword(e.target.value)} />
            </div>
            <div>
              <label htmlFor="delete-confirm" className="dp-label">Digite EXCLUIR para confirmar</label>
              <input id="delete-confirm" className="dp-input" value={deleteConfirm} onChange={(e) => setDeleteConfirm(e.target.value)} placeholder="EXCLUIR" />
            </div>
          </div>
          <button type="button" disabled={busy !== null || !deletePassword || deleteConfirm !== 'EXCLUIR'} onClick={deleteAccount} className="dp-btn-danger mt-3">
            Excluir minha conta
          </button>
        </div>
      </div>
    </section>
  );
}

export function SupportSection({
  apiSupport,
}: {
  apiSupport?: { email?: string | null; whatsapp?: string | null; url?: string | null } | null;
}) {
  const supportEmail = apiSupport?.email || SUPPORT_EMAIL;
  const whatsappDigits = (apiSupport?.whatsapp || SUPPORT_WHATSAPP).replace(/\D/g, '');
  const supportUrl = apiSupport?.url || '';
  return (
    <section id="suporte" aria-labelledby="customer-support-title" className="dp-card scroll-mt-24 p-5 sm:p-6">
      <h2 id="customer-support-title" className="flex items-center gap-2 text-lg font-semibold text-white">
        <LifeBuoy aria-hidden="true" className="h-5 w-5 text-primary-300" />
        Suporte
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-dark-300">
        Para pagamento/aprovação, cite o número do pedido. Para aparelho travado, cite o ID do aparelho e o horário
        da tarefa. Lembre: é uma farm caseira, então o retorno pode demorar fora do horário comercial.
      </p>

      {supportEmail || whatsappDigits || supportUrl ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {whatsappDigits && (
            <a
              href={`https://wa.me/${whatsappDigits}`}
              target="_blank"
              rel="noreferrer"
              className="dp-btn-success"
            >
              <MessageCircle aria-hidden="true" className="h-4 w-4" />
              WhatsApp do suporte
            </a>
          )}
          {supportEmail && (
            <a href={/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(supportEmail) ? `mailto:${supportEmail}` : "#"} className="dp-btn-ghost">
              <Mail aria-hidden="true" className="h-4 w-4" />
              {supportEmail}
            </a>
          )}
          {supportUrl && (
            <a href={supportUrl} target="_blank" rel="noreferrer" className="dp-btn-ghost">
              <LifeBuoy aria-hidden="true" className="h-4 w-4" />
              Canal de suporte
            </a>
          )}
        </div>
      ) : (
        <div className="dp-alert-warning mt-4">
          <AlertTriangle aria-hidden="true" className="h-5 w-5 flex-shrink-0" />
          <p>
            O canal de suporte ainda não foi configurado neste ambiente (backend: SUPPORT_EMAIL/SUPPORT_WHATSAPP;
            frontend: NEXT_PUBLIC_SUPPORT_*). Use o contato pelo qual você contratou o serviço.
          </p>
        </div>
      )}

      <nav aria-label="Documentos do serviço" className="mt-5 flex flex-wrap gap-x-4 gap-y-2 border-t border-white/10 pt-4 text-sm">
        <Link href="/planos" className="font-medium text-primary-300 underline-offset-4 hover:underline">
          Planos
        </Link>
        <Link href="/termos" className="text-dark-300 underline-offset-4 hover:text-white hover:underline">
          Termos de uso
        </Link>
        <Link href="/privacidade" className="text-dark-300 underline-offset-4 hover:text-white hover:underline">
          Privacidade
        </Link>
        <Link href="/uso-aceitavel" className="text-dark-300 underline-offset-4 hover:text-white hover:underline">
          Uso aceitável
        </Link>
      </nav>
    </section>
  );
}
