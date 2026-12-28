# Site público no Lovable — droidpulse.com.br

## Arquitetura escolhida (não misturar as camadas)

| Endereço | Onde fica | Função |
|---|---|---|
| `droidpulse.com.br` e `www.droidpulse.com.br` | **Lovable** | Site público/vitrine: apresentação, planos, FAQ e botões |
| `app.droidpulse.com.br` | Nuvem portátil (Render/Oracle/Cloud Run/VPS) | Portal do cliente: cadastro, login, pedidos, aparelhos, suporte |
| `admin.droidpulse.com.br` | Nuvem portátil (Render/Oracle/Cloud Run/VPS) | Painel do operador |
| `api.droidpulse.com.br` | Nuvem portátil (Render/Oracle/Cloud Run/VPS) | Backend, banco de dados, licenças, fila de tarefas |
| PC do operador (Ubuntu) | Casa/escritório | Agente local + Androids redroid, conexão **outbound-only** para a API |

**Regra de ouro:** no Lovable **não** entram login, cadastro, senha, dados de
cliente, pagamento, Pix, chave de licença, proxy nem qualquer segredo. O site
só apresenta e manda a pessoa para `https://app.droidpulse.com.br`. Se o
Lovable cair ou for trocado, nenhum dado de cliente é afetado.

## Prompt completo para colar no Lovable

```text
Crie um site público em português brasileiro para o DroidPulse, uma farm de
celulares Android na nuvem para automação de tarefas básicas em aplicativos.

IMPORTANTE — limites do site:
- É apenas uma vitrine pública. NÃO crie login, cadastro, área do cliente,
  checkout, pagamento, formulário com dados pessoais nem integração com banco
  de dados, Supabase, API ou webhooks.
- Todos os botões de ação devem ser links externos para
  https://app.droidpulse.com.br (planos/contratar) e
  https://app.droidpulse.com.br/cliente (entrar).
- Não prometa resultado garantido, seguidores, renda ou burlar regras de
  aplicativos de terceiros. Use linguagem honesta: aparelhos Android
  dedicados, tarefas programadas e controle pelo portal.

Identidade visual:
- Tema escuro premium, fundo quase preto azulado, acento azul/ciano,
  tipografia moderna sem serifa, cantos arredondados, sombras suaves.
- Hero com mockup de vários celulares Android em grade, um deles com vídeo
  vertical em reprodução (imagem ilustrativa, sem marca de terceiros).
- Responsivo, rápido, acessível (contraste, foco visível, alt text).

Estrutura da página inicial:
1. Header fixo: logo "DroidPulse", links Planos, Como funciona, FAQ e botão
   "Entrar" (link externo para o portal).
2. Hero: título "Seus Androids trabalhando por você, 24 horas", subtítulo
   explicando aparelhos dedicados controlados pelo portal, botões
   "Ver planos" e "Entrar no portal".
3. Como funciona em 3 passos: escolha o plano; seus aparelhos são
   provisionados; programe tarefas e acompanhe pelo portal.
4. Benefícios: aparelho dedicado por cliente, proxy e localização por
   aparelho, tarefas programadas (instalar/abrir apps, rolar, tocar, esperar),
   histórico de execução, suporte pelo portal.
5. Planos (preços mensais, sem inventar desconto):
   - Starter: R$ 129/mês — 2 aparelhos Android.
   - Pro: R$ 299/mês — 5 aparelhos Android. (destaque "Mais escolhido")
   - Agency: R$ 799/mês — 15 aparelhos Android, sujeito à capacidade.
   Cada card com botão "Contratar" linkando para
   https://app.droidpulse.com.br/planos.
6. Capacidade e transparência: desempenho depende do aplicativo e da rede;
   planos maiores podem entrar em lista de espera conforme a capacidade da
   farm; uso deve respeitar os termos dos aplicativos utilizados.
7. FAQ com as perguntas e respostas fornecidas abaixo.
8. Rodapé: DroidPulse, links Termos, Privacidade e Uso aceitável apontando
   para https://app.droidpulse.com.br/termos,
   https://app.droidpulse.com.br/privacidade e
   https://app.droidpulse.com.br/uso-aceitavel, e aviso de que o site não
   coleta dados de pagamento.

SEO: title "DroidPulse — Farm de celulares Android na nuvem", meta description
"Alugue aparelhos Android dedicados, programe tarefas em aplicativos e
controle tudo pelo portal. Planos a partir de R$ 129/mês.", Open Graph com a
imagem do hero, lang pt-BR, headings em ordem e texto alternativo nas imagens.
```

## Textos prontos (FAQ)

**O que é o DroidPulse?**
Uma farm de celulares Android: você aluga aparelhos dedicados, programa
tarefas básicas em aplicativos e acompanha tudo pelo portal do cliente, sem
precisar deixar seu celular pessoal ocupado.

**Preciso deixar meu computador ligado?**
Não. Os aparelhos rodam na infraestrutura do DroidPulse e você controla pelo
navegador, de onde estiver.

**Como pago e recebo o acesso?**
Você escolhe o plano no portal (`app.droidpulse.com.br`), faz o pagamento
pelas instruções exibidas lá e, após a confirmação, sua licença e aparelhos
são liberados na sua conta. Este site público não recebe pagamento nem dados
pessoais.

**Posso cancelar quando quiser?**
Sim. Sem renovação, a licença vence ao fim do período pago e os aparelhos são
desligados. Consulte os Termos no portal para reembolso e prazos.

**O DroidPulse garante seguidores ou resultados em aplicativos?**
Não. Entregamos aparelhos e automação de tarefas; resultado depende do seu
conteúdo, da sua conta e das regras de cada aplicativo. Uso que viole termos
de terceiros pode gerar bloqueio da conta pelo próprio aplicativo.

**Meus dados ficam onde?**
Conta, licença e tarefas ficam no sistema em `app.droidpulse.com.br`, com
sessões protegidas e acesso restrito aos seus próprios aparelhos. Este site é
só a vitrine e não coleta dados de clientes.

## Domínio e DNS (quando registrar droidpulse.com.br)

Pré-requisito: domínio registrado (ex.: Registro.br, ~R$ 40/ano) e acesso ao
painel de DNS. **Nada aqui foi comprado ainda.**

1. **Lovable (raiz + www):** no projeto do Lovable, abra
   Settings → Domains → Connect domain, informe `droidpulse.com.br` e siga os
   registros que o Lovable mostrar (normalmente um registro `A` para a raiz e
   `CNAME` para `www`). Use exatamente os valores exibidos na sua conta —
   eles podem mudar; não copie IP de tutorial antigo.
2. **Portal/admin/API (nuvem):** crie registros apontando para o servidor:
   - `app` → `A`/`CNAME` para o host do portal;
   - `admin` → `A`/`CNAME` para o host do painel;
   - `api` → `A`/`CNAME` para o host da API.
   No Render, use os `CNAME` que o serviço indicar; em VPS, `A` para o IP do
   servidor, com HTTPS via Caddy (perfil `https` do Compose).
3. **HTTPS:** aguarde o certificado de cada subdomínio antes de divulgar.
   Configure no backend `DROIDPULSE_CORS_ORIGINS=https://app.droidpulse.com.br`
   (e o admin, se separado) e no frontend
   `NEXT_PUBLIC_API_URL=https://api.droidpulse.com.br`.
4. **E-mail (opcional, depois):** SPF/DKIM/DMARC só quando houver e-mail
   transacional; nunca aponte MX sem provedor configurado.
5. **Conferência:** `https://droidpulse.com.br` abre a vitrine;
   botões levam ao `app.`; login só existe no `app.`/`admin.`;
   nenhum formulário do Lovable pede senha ou pagamento.

## Checklist de publicação do site

- [ ] Prompt acima aplicado e textos revisados (preços 129/299/799).
- [ ] Todos os CTA apontam para `https://app.droidpulse.com.br...`.
- [ ] Sem login/cadastro/pagamento/formulário de dados no Lovable.
- [ ] Termos/Privacidade/Uso aceitável linkados para o portal.
- [ ] SEO/Open Graph/lang pt-BR conferidos no celular e no desktop.
- [ ] Domínio conectado e HTTPS válido na raiz e no `www`.


## Trocar o provedor sem mexer na vitrine

A vitrine no Lovable não muda quando app/API migram: os botões continuam para
`app.droidpulse.com.br` e só os registros DNS de `app/admin/api` mudam.
Procedimento completo, TTL, backup, cutover e rollback em
[MIGRACAO.md](MIGRACAO.md). Nunca coloque no Lovable segredo, token, URL de
banco, chave Pix ou dado de cliente para “facilitar” a migração.
