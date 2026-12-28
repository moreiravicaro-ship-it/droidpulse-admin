# DroidPulse Cloud - Admin Panel

Painel administrativo moderno para o **DroidPulse Cloud** - Infraestrutura Elástica de Dispositivos Android em Nuvem.

## 🚀 Tech Stack

- **Framework**: Next.js 14 (App Router)
- **Language**: TypeScript
- **Styling**: Tailwind CSS
- **State Management**: Zustand
- **Forms**: React Hook Form + Zod
- **Charts**: Recharts
- **UI Components**: Lucide React, Sonner (toasts)
- **Tables**: TanStack Table (TanStack React Table)
- **Forms Validation**: Zod + @hookform/resolvers

## 📦 Instalação

```bash
# Instalar dependências
npm install

# Copiar variáveis de ambiente
cp .env.example .env.local

# Rodar em desenvolvimento
npm run dev

# Build para produção
npm run build

# Iniciar em produção
npm start
```

## 🔧 Scripts Disponíveis

| Comando | Descrição |
|---------|-----------|
| `npm run dev` | Inicia servidor de desenvolvimento |
| `npm run build` | Build para produção |
| `npm run start` | Inicia servidor de produção |
| `npm run lint` | Executa ESLint |
| `npm run type-check` | Verifica tipos TypeScript |
| `npm run test` | Executa testes Jest |

## 🌐 Variáveis de Ambiente

| Variável | Obrigatória | Descrição |
|----------|-------------|-----------|
| `NEXT_PUBLIC_API_URL` | Sim | URL do backend DroidPulse (ex: `https://api.droidpulse.com.br`) |
| `NEXT_PUBLIC_WS_URL` | Sim | URL WebSocket para real-time (ex: `wss://api.droidpulse.com.br`) |
| `NEXT_PUBLIC_APP_NAME` | Não | Nome do app (padrão: "DroidPulse Cloud Admin") |
| `NEXT_PUBLIC_APP_VERSION` | Não | Versão do app (padrão: "8.0.0") |

## 🚀 Deploy no Lovable

1. Conecte este repositório no [Lovable](https://lovable.dev)
2. O Lovable detecta automaticamente Next.js + Tailwind
3. Configure as variáveis de ambiente no painel do Lovable
4. Deploy automático a cada push na `main`

## 📁 Estrutura do Projeto

```
src/
├── app/                    # Next.js App Router
│   ├── layout.tsx         # Layout principal
│   ├── page.tsx           # Página inicial (Dashboard/Login)
│   ├── providers.tsx      # Providers (Session, Toaster)
│   └── globals.css        # Estilos globais + Tailwind
├── components/
│   ├── dashboard.tsx      # Dashboard principal
│   ├── stats-cards.tsx    # Cards de estatísticas
│   ├── devices-table.tsx  # Tabela de dispositivos
│   ├── shifts-table.tsx   # Tabela de turnos
│   ├── revenue-chart.tsx  # Gráfico de receita
│   ├── license-modal.tsx  # Modal de criação de licença
│   └── auth/
│       └── login-form.tsx # Formulário de login
├── lib/
│   └── auth.ts            # Zustand store + Axios
└── types/
    └── index.ts           # Tipos TypeScript compartilhados
```

## 🔐 Autenticação

O painel usa **token administrativo** (header `X-Admin-Token`) para autenticação. O token é configurado no backend DroidPulse.

## 📊 Funcionalidades

- ✅ Dashboard com métricas em tempo real
- ✅ Gestão de licenças (criar, listar, renovar)
- ✅ Gestão de dispositivos (status, GPS, proxy)
- ✅ Histórico de turnos
- ✅ Gráfico de receita projetada
- ✅ Tabelas com ordenação, filtros, paginação
- ✅ Modais para ações (criar licença, etc.)
- ✅ Toasts para feedback do usuário
- ✅ Tema dark/light (Tailwind dark mode)
- ✅ Responsivo (mobile-first)

## 🔗 Links Úteis

- [Next.js Docs](https://nextjs.org/docs)
- [Tailwind CSS](https://tailwindcss.com/docs)
- [Zustand](https://github.com/pmndrs/zustand)
- [TanStack Table](https://tanstack.com/table)
- [React Hook Form](https://react-hook-form.com)
- [Zod](https://zod.dev)

---

**DroidPulse Cloud v8.0** — Infraestrutura Elástica de Dispositivos Android em Nuvem
## 🔌 Contrato esperado do backend

O painel envia o token administrativo no header `X-Admin-Token` e espera estes endpoints em `NEXT_PUBLIC_API_URL`:

| Método | Endpoint | Uso |
|---|---|---|
| `GET` | `/admin/stats` | Estatísticas do dashboard e validação do token |
| `GET` | `/admin/licenses?page=1&page_size=100` | Lista de licenças |
| `POST` | `/admin/create-license` | Criação de licença |
| `GET` | `/admin/devices?page=1&page_size=100` | Lista de dispositivos |
| `POST` | `/admin/devices/{id}/rotate-proxy` | Rotação de proxy |
| `DELETE` | `/admin/devices/{id}` | Exclusão de dispositivo |
| `GET` | `/admin/shifts?page=1&page_size=100` | Histórico de turnos |
| `POST` | `/devices/start-shift` | Iniciar turno |
| `POST` | `/devices/stop-shift` | Parar turno |

Listas podem retornar um array direto ou um objeto com `items`, `results` ou `data`.

## Farm de celulares Android

O DroidPulse inclui portal do cliente em `/cliente`, ativação por licença,
isolamento por cliente, fila persistida de tarefas e worker com três
provedores: `simulated` (sem custo), `vmos` (Android alugado) e `redroid`
(self-hosted via ADB). Leia [FARM.md](FARM.md) antes de vender: VPS barato
roda painel/API/banco/worker, mas a farm real exige VMOS ou servidor
dedicado/VDS adequado para redroid.

## Instalação em casa e portal comercial

- Instaladores Windows/Linux, diagnóstico e passo a passo: [installer/README.md](installer/README.md).
- Página pública de planos: `/planos` (Starter R$ 129/2, Pro R$ 299/5, Agency R$ 799/15).
- Portal do cliente: `/cliente`; painel admin: `/`. Ambos usam o mesmo backend/banco: pedidos, pagamentos informados, tarefas e suporte do cliente aparecem no admin; aprovação, renovação, suspensão, aparelhos, proxy e status do admin refletem no cliente.
- Pagamento é **Pix manual**: configure `PIX_KEY`, `PIX_RECIPIENT_NAME`, `PIX_CITY` e `PIX_INSTRUCTIONS` somente no `.env` do servidor. Sem chave configurada, o portal orienta falar com suporte e não inventa chave. Não há gateway, webhook ou confirmação automática.
- No PC Ryzen 5 2600X/RX 6600/32 GB/Windows 11, a estimativa é 3–4 Androids com TikTok simultâneos e até 5 em tarefas leves. Redroid nativo no Windows não é prometido; farm real exige Ubuntu/WSL2 compatível ou dual boot e validação de 1 aparelho.
