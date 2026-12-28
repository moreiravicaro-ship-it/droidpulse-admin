/**
 * Planos comerciais conhecidos. A página /planos tenta buscar GET /plans na
 * API e só usa esta lista como reserva (fallback) se o endpoint ainda não
 * existir — preços/aparelhos são os já praticados no painel.
 */
export interface Plan {
  slug: string;
  name: string;
  priceBrl: number;
  maxDevices: number;
  audience: string;
  features: string[];
  highlighted?: boolean;
}

export const FALLBACK_PLANS: Plan[] = [
  {
    slug: 'starter',
    name: 'Starter',
    priceBrl: 129,
    maxDevices: 2,
    audience: 'Autônomos e criadores',
    features: [
      '2 aparelhos Android',
      'Portal do cliente com tarefas e histórico',
      'Rotina TikTok (abrir + rolar)',
      'Status do aparelho e do provedor em tempo real',
    ],
  },
  {
    slug: 'pro',
    name: 'Pro',
    priceBrl: 299,
    maxDevices: 5,
    audience: 'Gestores e lojas',
    highlighted: true,
    features: [
      '5 aparelhos Android',
      'Tudo do Starter',
      'Fila de tarefas para vários aparelhos',
      'Prioridade na capacidade estimada da farm',
    ],
  },
  {
    slug: 'agency',
    name: 'Agency',
    priceBrl: 799,
    maxDevices: 15,
    audience: 'Agências e QA mobile',
    features: [
      '15 aparelhos Android',
      'Tudo do Pro',
      'Volume para campanhas e testes',
      'Aparelhos acima da capacidade estimada entram em fila até a farm crescer',
    ],
  },
];

/** Normaliza respostas prováveis de GET /plans sem quebrar se o formato variar. */
export function normalizePlans(data: any): Plan[] | null {
  const items = Array.isArray(data) ? data : data?.items ?? data?.plans ?? data?.data;
  if (!Array.isArray(items) || items.length === 0) return null;
  const plans = items
    .map((item: any): Plan | null => {
      const maxDevices = Number(item?.max_devices ?? item?.devices ?? item?.device_limit);
      const priceBrl = Number(item?.price_brl ?? item?.price ?? item?.amount_brl ?? item?.monthly_price ?? (item?.price_cents ? item.price_cents / 100 : NaN));
      const name = String(item?.name ?? item?.title ?? '').trim();
      if (!name || !Number.isFinite(maxDevices) || !Number.isFinite(priceBrl)) return null;
      return {
        slug: String(item?.slug ?? item?.code ?? item?.id ?? name).toLowerCase().replace(/\s+/g, '-'),
        name,
        priceBrl,
        maxDevices,
        audience: String(item?.audience ?? item?.description ?? ''),
        features: Array.isArray(item?.features) ? item.features.map(String) : [],
        highlighted: Boolean(item?.highlighted ?? item?.featured),
      };
    })
    .filter((plan): plan is Plan => plan !== null);
  return plans.length > 0 ? plans : null;
}

export function formatBrl(value?: number | null): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return value.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}
