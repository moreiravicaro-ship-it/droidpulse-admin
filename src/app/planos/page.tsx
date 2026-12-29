'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { Check, Gauge, Info, QrCode, ShieldCheck, Smartphone } from 'lucide-react';
import { PublicShell } from '@/components/public-shell';
import { FARM_CAPACITY, FARM_HARDWARE } from '@/components/farm-status';
import { API_URL } from '@/lib/api-url';
import { FALLBACK_PLANS, formatBrl, normalizePlans, type Plan } from '@/lib/plans';

export default function PlansPage() {
  const [plans, setPlans] = useState<Plan[]>(FALLBACK_PLANS);
  const [fromApi, setFromApi] = useState(false);

  useEffect(() => {
    let cancelled = false;
    axios
      .get(`${API_URL}/plans`, { timeout: 10000 })
      .then((response) => {
        const normalized = normalizePlans(response.data);
        if (!cancelled && normalized) {
          setPlans(normalized);
          setFromApi(true);
        }
      })
      .catch(() => undefined); // sem endpoint ainda: mantém a tabela conhecida
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <PublicShell
      title="Planos da farm Android"
      intro="Aparelhos Android operados a partir de casa, com portal para iniciar, parar e enviar tarefas. Escolha o plano, crie sua conta e faça o pedido — o pagamento é via Pix manual, com aprovação do administrador (sem gateway automático)."
    >
      <div className="grid gap-5 md:grid-cols-3">
        {plans.map((plan) => (
          <article
            key={plan.slug}
            aria-labelledby={`plan-${plan.slug}-name`}
            className={`dp-card relative flex flex-col p-6 ${plan.highlighted ? 'border-primary-400/50 ring-1 ring-primary-400/40' : ''}`}
          >
            {plan.highlighted && (
              <span className="absolute -top-3 left-6 rounded-full bg-primary-600 px-3 py-1 text-xs font-semibold text-white">
                Mais escolhido
              </span>
            )}
            <h2 id={`plan-${plan.slug}-name`} className="text-xl font-bold text-white">
              {plan.name}
            </h2>
            {plan.audience && <p className="mt-1 text-sm text-dark-400">{plan.audience}</p>}
            <p className="mt-5">
              <span className="text-4xl font-bold text-white">{formatBrl(plan.priceBrl)}</span>
              <span className="text-dark-400"> /mês</span>
            </p>
            <p className="mt-2 inline-flex items-center gap-2 text-sm font-medium text-primary-300">
              <Smartphone aria-hidden="true" className="h-4 w-4" />
              {plan.maxDevices} aparelho(s) Android
            </p>
            <ul className="mt-5 flex-1 space-y-2.5 text-sm text-dark-200">
              {plan.features.map((feature) => (
                <li key={feature} className="flex items-start gap-2">
                  <Check aria-hidden="true" className="mt-0.5 h-4 w-4 flex-shrink-0 text-green-400" />
                  {feature}
                </li>
              ))}
            </ul>
            <Link
              href={`/cliente?plan=${encodeURIComponent(plan.slug)}`}
              className={`${plan.highlighted ? 'dp-btn-primary' : 'dp-btn-ghost'} mt-6 w-full py-3`}
              aria-label={`Assinar o plano ${plan.name} por ${formatBrl(plan.priceBrl)} por mês`}
            >
              Assinar {plan.name}
            </Link>
          </article>
        ))}
      </div>

      <p className="mt-3 text-xs text-dark-500" aria-live="polite">
        {fromApi
          ? 'Preços carregados da API.'
          : 'Preços da tabela vigente do painel (a API de planos ainda não respondeu neste ambiente).'}
      </p>

      <section aria-labelledby="plans-compare-title" className="dp-card mt-10 overflow-hidden">
        <h2 id="plans-compare-title" className="border-b border-white/10 p-5 text-lg font-semibold text-white sm:p-6">
          Comparação rápida
        </h2>
        <div className="overflow-x-auto" role="region" aria-label="Tabela comparativa de planos" tabIndex={0}>
          <table className="w-full min-w-[560px] text-sm">
            <caption className="sr-only">Comparação entre os planos Starter, Pro e Agency</caption>
            <thead>
              <tr className="border-b border-white/10 bg-dark-700/40 text-left text-xs font-semibold uppercase tracking-wider text-dark-300">
                <th scope="col" className="px-5 py-3">Recurso</th>
                {plans.map((plan) => (
                  <th key={plan.slug} scope="col" className="px-5 py-3">
                    {plan.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-dark-200">
              <tr>
                <th scope="row" className="px-5 py-3.5 text-left font-medium text-white">Preço mensal</th>
                {plans.map((plan) => (
                  <td key={plan.slug} className="px-5 py-3.5">{formatBrl(plan.priceBrl)}</td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="px-5 py-3.5 text-left font-medium text-white">Aparelhos</th>
                {plans.map((plan) => (
                  <td key={plan.slug} className="px-5 py-3.5">{plan.maxDevices}</td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="px-5 py-3.5 text-left font-medium text-white">Custo por aparelho</th>
                {plans.map((plan) => (
                  <td key={plan.slug} className="px-5 py-3.5">
                    {formatBrl(Math.round((plan.priceBrl / plan.maxDevices) * 100) / 100)}
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="px-5 py-3.5 text-left font-medium text-white">Portal, tarefas e histórico</th>
                {plans.map((plan) => (
                  <td key={plan.slug} className="px-5 py-3.5">
                    <Check aria-label="Incluído" className="h-4 w-4 text-green-400" />
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row" className="px-5 py-3.5 text-left font-medium text-white">Indicado para</th>
                {plans.map((plan) => (
                  <td key={plan.slug} className="px-5 py-3.5">{plan.audience || '—'}</td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <div className="mt-6 grid gap-5 lg:grid-cols-3">
        <section aria-labelledby="plans-capacity-title" className="dp-card p-5 sm:p-6">
          <h2 id="plans-capacity-title" className="flex items-center gap-2 font-semibold text-white">
            <Gauge aria-hidden="true" className="h-5 w-5 text-cyan-300" />
            Capacidade realista
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-dark-300">
            A farm atual ({FARM_HARDWARE}) roda, em <strong className="text-amber-300">estimativa</strong>,{' '}
            {FARM_CAPACITY.tiktok} TikTok simultâneos ou até {FARM_CAPACITY.light} apps leves. Planos com mais
            aparelhos que isso funcionam em fila/rotação até a farm crescer — sem promessa de todos rodando ao
            mesmo tempo.
          </p>
        </section>

        <section aria-labelledby="plans-payment-title" className="dp-card p-5 sm:p-6">
          <h2 id="plans-payment-title" className="flex items-center gap-2 font-semibold text-white">
            <QrCode aria-hidden="true" className="h-5 w-5 text-green-300" />
            Pagamento via Pix manual
          </h2>
          <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm leading-relaxed text-dark-300">
            <li>Crie sua conta no portal e faça o pedido do plano.</li>
            <li>Siga as instruções de Pix exibidas no pedido (chave informada pelo administrador).</li>
            <li>Avise o pagamento pelo portal; o administrador confere e aprova.</li>
            <li>Com a aprovação, sua licença e aparelhos são liberados.</li>
          </ol>
          <p className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-dark-400">
            <Info aria-hidden="true" className="mt-0.5 h-4 w-4 flex-shrink-0" />
            Não há gateway nem Pix automático: a confirmação é manual, então pode levar algum tempo.
          </p>
        </section>

        <section aria-labelledby="plans-honesty-title" className="dp-card p-5 sm:p-6">
          <h2 id="plans-honesty-title" className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck aria-hidden="true" className="h-5 w-5 text-primary-300" />
            Sem letra miúda
          </h2>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-dark-300">
            <li>É uma farm caseira: queda de luz/internet em casa pode interromper os aparelhos.</li>
            <li>Enquanto o provedor estiver em modo simulação, nenhum Android real é acionado — o portal avisa.</li>
            <li>Tela remota ao vivo só quando o streaming for configurado; nada de imagem fingida.</li>
            <li>
              Não funcionou ou o suporte não atendeu? Você tem <strong className="text-white">7 dias corridos</strong>{' '}
              para desistir e receber seu dinheiro de volta, conforme o Código de Defesa do Consumidor.
            </li>
            <li>Cancelamento pelo portal, sem multa: o acesso vai até o fim do período já pago.</li>
          </ul>
          <p className="mt-3 text-sm text-dark-300">
            Leia os{' '}
            <Link href="/termos" className="font-medium text-primary-300 underline-offset-4 hover:underline">
              termos
            </Link>{' '}
            e o{' '}
            <Link href="/uso-aceitavel" className="font-medium text-primary-300 underline-offset-4 hover:underline">
              uso aceitável
            </Link>{' '}
            antes de assinar.
          </p>
        </section>
      </div>
    </PublicShell>
  );
}
