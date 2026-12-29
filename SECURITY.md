# Segurança e proteção de dados — DroidPulse

Este documento é operacional. Ele não substitui revisão jurídica/LGPD nem
teste de invasão independente.

## Princípios

- Coletar o mínimo necessário. **Não coletar CPF, documento, cartão ou senha
  de terceiros.** Pagamento por cartão/Pix automático deve ficar em gateway
  especializado; o DroidPulse guarda apenas referência/status do pedido.
- Cliente só acessa os próprios dados. Admin é área separada, com sessão curta
  e 2FA TOTP opcional (recomendado ativar).
- Segredos ficam fora do Git, em variáveis de ambiente/cofre do provedor.
- Produção, homologação e desenvolvimento usam bancos, chaves e domínios
  separados. Nunca copie banco de produção para teste sem anonimizar.

## Inventário de dados e finalidade

| Dado | Finalidade | Minimização/proteção |
|---|---|---|
| E-mail, nome opcional, telefone opcional | Conta, suporte e licença | Nome/telefone cifrados em repouso quando `DROIDPULSE_SECRET_KEY` está definida; admin vê e-mail/telefone mascarados nas listas |
| Hash de senha, segredo TOTP cifrado, hashes de códigos de recuperação | Autenticação | PBKDF2-HMAC-SHA256; TOTP cifrado; recuperação de uso único |
| Plano, pedido, referência e status Pix | Contratação e ativação | Sem cartão/documento; comprovante textual cifrado quando a chave está definida |
| Licença, aparelhos, provedor, cidade-alvo | Provisionamento da farm | Chave de licença não é exibida nas listas; proxy/senha nunca vão ao cliente |
| Tarefas, horários, status e erros resumidos | Executar o serviço e suporte | URL de APK mascarada na resposta; erro bruto do provedor não é exibido |
| Tickets e mensagens | Suporte | Assunto/corpo cifrados em repouso quando a chave está definida |
| Auditoria e log HTTP | Segurança e investigação | Sem corpo, query, token, senha ou conteúdo do ticket; detalhes passam por allowlist |
| IP nas tentativas de login | Rate limit/bloqueio | Usado em memória, com chave derivada por hash; não é gravado na auditoria |

Bases legais prováveis: execução de contrato, legítimo interesse para
segurança/prevenção de abuso e cumprimento de obrigação legal. Consentimento
para Termos/Privacidade é registrado com data e versão no cadastro. Marketing
exigiria consentimento separado e específico.

## Controles implementados

- Sessões JWT assinadas com expiração curta (admin 2h, cliente 8h por padrão),
  `jti`, revogação no logout, invalidação ao trocar senha/ativar ou desativar
  2FA e ao suspender cliente.
- Senha de cliente com mínimo de 10 caracteres, letras e números; hash
  PBKDF2 com 600 mil iterações para novos hashes.
- Rate limit e bloqueio progressivo em login, cadastro, recuperação, ativação
  de licença, pedidos, pagamento informado, suporte e tarefas.
- Cadastro com e-mail existente retorna resposta genérica `202`; recuperação
  de senha também é genérica. Ativação de licença usa erro único.
- Autorização por dono em pedidos, tickets, tarefas e aparelhos (IDOR retorna
  404). Admin exige sessão própria; token interno bruto só é aceito se
  `DROIDPULSE_ALLOW_INTERNAL_ADMIN_TOKEN=1` (não usar em produção pública).
- CORS por allowlist, sem credenciais de cookie; mutações cross-origin fora da
  allowlist são recusadas. Como a autenticação é por header Bearer, CSRF
  clássico não se aplica; não migrar para cookie sem token CSRF e SameSite.
- Headers CSP, HSTS em HTTPS, `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy` e `no-store` em áreas
  autenticadas. Docs/OpenAPI desligados por padrão.
- Limite de payload, modelos com campos extras recusados e limites de tamanho.
- APK somente por URL HTTPS pública, sem credenciais, com bloqueio de
  localhost/rede interna/IP privado, redirects revalidados, teto de tamanho e
  checagem de assinatura ZIP/APK no download do redroid. Defina
  `DROIDPULSE_APK_HOST_ALLOWLIST` em produção sempre que possível.
- VMOS somente HTTPS em host allowlist. ADB redroid somente hostname interno
  ou IP privado; nunca exponha ADB na internet.
- Worker revalida licença/cliente/aparelho antes de executar e limita esperas
  e repetições para não travar a fila.
- Docker: usuários não-root nas imagens da aplicação, portas locais no Compose,
  `no-new-privileges` e `cap_drop: ALL` em backend/worker/frontend.

## 2FA e recuperação

- Cliente: portal → perfil/segurança (endpoints `/customer/2fa/setup`,
  `/confirm`, `/disable`). Admin: endpoints `/admin/2fa/setup`, `/confirm`,
  `/disable`, sempre autenticado.
- Exige `DROIDPULSE_SECRET_KEY` para cifrar o segredo TOTP.
- Na confirmação são gerados 8 códigos de recuperação de uso único. Guarde-os
  fora do portal; eles não são exibidos novamente.
- Perda total de senha + 2FA: recuperação assistida pelo suporte, com
  verificação de identidade proporcional ao risco, registro em auditoria e
  revogação das sessões. Nunca peça senha, código TOTP ou código de recuperação
  por WhatsApp/e-mail.

## Variáveis obrigatórias em produção

```text
DROIDPULSE_ENV=production
DROIDPULSE_SESSION_SIGNING_KEY=<aleatório com 32+ caracteres, separado do token interno>
DROIDPULSE_ADMIN_TOKEN=<aleatório forte, só para operação interna>
DROIDPULSE_ADMIN_EMAIL=...
DROIDPULSE_ADMIN_PASSWORD=<senha longa e única>
DROIDPULSE_SECRET_KEY=<chave Fernet>
DROIDPULSE_REQUIRE_FIELD_ENCRYPTION=1
DROIDPULSE_CORS_ORIGINS=https://app.seudominio.com.br
DATABASE_URL=<PostgreSQL persistente com TLS quando disponível>
BACKUP_ENCRYPTION_PASSPHRASE=<frase longa guardada fora do servidor>
```

Gere a chave Fernet com:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Não reutilize a mesma chave entre ambientes. Rotação planejada: gere nova
chave, mantenha a antiga disponível durante a migração, recifre os campos,
valide leitura, revogue sessões se necessário e só então destrua a antiga.
Hoje o código usa uma chave ativa; rotação completa exige janela de manutenção
ou evolução para MultiFernet.

## Backup e restauração

- O Compose gera backup diário do PostgreSQL. Com
  `BACKUP_ENCRYPTION_PASSPHRASE`, o arquivo sai `.dump.enc` cifrado com
  AES-256/PBKDF2. Sem a frase, ele avisa e gera dump sem cifra: **não use
  assim em produção**.
- Copie backups cifrados para fora do servidor (outra conta/região), com
  acesso mínimo e retenção definida. Backup no mesmo disco não protege contra
  perda do servidor.
- Produção gratuita atual: `ops/backup-workflow.yml` instalado em `.github/workflows/` (GitHub Actions,
  diário, artifact privado por 30 dias) — passo manual único de secrets e
  procedimento completo em `ops/BACKUP.md`. Baixar 1x/mês p/ cópia offline.
- Teste de restauração trimestral, em ambiente isolado:

```bash
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_ENCRYPTION_PASSPHRASE \
  -in droidpulse-AAAAMMDD-HHMMSS.dump.enc -out /tmp/restore.dump
createdb droidpulse_restore_test
pg_restore --clean --if-exists -d droidpulse_restore_test /tmp/restore.dump
psql droidpulse_restore_test -c "select count(*) from customers;"
rm /tmp/restore.dump
```

Registre data, responsável, arquivo usado e resultado. Nunca restaure por cima
de produção sem snapshot e plano de retorno.

## Retenção, exportação e exclusão

- Conta ativa: dados mantidos para operar o serviço.
- Cliente pode exportar os próprios dados em `GET /customer/data-export` e
  excluir a conta em `DELETE /customer/account` após encerrar assinatura ativa.
  A exclusão remove/anonimiza dados pessoais e conteúdo de suporte; registros
  financeiros/operacionais mínimos podem ser retidos pelo prazo legal.
- Sugestão operacional a validar juridicamente: tickets fechados 12 meses,
  tarefas/logs técnicos 90 dias, auditoria de segurança 12 meses, backups
  14–30 dias, pedidos/pagamentos pelo prazo fiscal aplicável.
- Pedidos LGPD (acesso, correção, exclusão, informação de compartilhamento)
  devem ser registrados, respondidos pelo canal oficial e executados sem pedir
  documento desnecessário. Se houver dúvida de identidade, peça apenas o
  mínimo para confirmar a titularidade.

## Checklist antes de cobrar clientes

- [ ] Domínio próprio com HTTPS válido no painel e na API.
- [ ] Banco PostgreSQL persistente, backup cifrado externo e restauração testada.
- [ ] `DROIDPULSE_SECRET_KEY`, chave de assinatura separada e senhas fortes no cofre.
- [ ] 2FA do admin ativado e códigos de recuperação guardados offline.
- [x] CORS somente com o domínio real do portal (vitrine Lovable fora do CORS).
- [ ] `DROIDPULSE_TRUST_PROXY=1` somente atrás de proxy confiável que sobrescreve
      `X-Forwarded-For`; caso contrário, deixe `0`.
- [ ] Allowlist de hosts de APK e teste com 1 aparelho real/proxy brasileiro.
- [ ] Gateway de pagamento contratado, se houver Pix/cartão automático; webhook
      assinado, idempotência e conciliação testados.
- [x] Verificação de e-mail: código via SMTP opcional ou processo assistido
      formalizado no portal (admin marca verificado após conferir identidade).
      Recuperação de senha segue assistida sem SMTP.
- [x] Termos/privacidade com fornecedor IVC, CDC 7 dias, cancelamento pelo portal e operadores; revisão jurídica final recomendada.
- [ ] Monitoramento de uptime, disco, fila, erros e alertas de login/pedido.
- [x] Dependabot ativo (npm/pip/actions) e rotina mensal em
      `ops/VULNERABILIDADES.md`; `pip-audit` limpo em 2026-12-29, `npm audit`
      roda no CI (rede local bloqueia). CI pronto em `ops/ci-workflow.yml`,
      falta instalar em `.github/workflows/ci.yml` (escopo workflow).
- [x] Branch protection básica na main (sem force-push/exclusão); endurecer
      com status checks após o CI rodar verde.

## Resposta a incidente/vazamento

1. Contenha: tire o serviço do ar ou bloqueie a rota afetada, revogue sessões
   (troque a chave de assinatura), desative contas/provedores comprometidos e
   preserve logs/evidências sem alterar o banco.
2. Rotacione segredos afetados: senha admin, token interno, chave de
   assinatura, chave Fernet (com plano de recifragem), VMOS, proxy, banco e
   gateway. Force troca de senha/2FA se houver risco às contas.
3. Identifique escopo: quais dados, clientes, período e origem provável.
   Não apague evidência para “limpar” o incidente.
4. Comunique clientes afetados em linguagem clara: o que aconteceu, quais
   dados, riscos, o que foi feito e o que eles devem fazer. Avalie comunicação
   à ANPD e prazos legais com apoio jurídico.
5. Corrija a causa, adicione teste de regressão, restaure de backup limpo se
   necessário e registre lições aprendidas.

## Riscos que dependem de infraestrutura/decisão

- Sem domínio/HTTPS próprio, HSTS e confiança do portal ficam limitados.
- Sem PostgreSQL persistente, dados podem sumir em reinício/deploy.
- Rate limit atual é por processo; múltiplas instâncias exigem Redis ou limite
  no proxy/gateway.
- Sem gateway, Pix continua manual e sujeito a conferência humana.
- Sem verificação de e-mail, existe risco de cadastro com e-mail de terceiro;
  não libere benefício sensível só por cadastro.
- Farm/Android de terceiros pode ter regras próprias; uso indevido pode gerar
  bloqueio de contas. Mantenha uso aceitável e suporte preparados.

## Site público, nuvem e farm local

- **Lovable (`droidpulse.com.br`) é só vitrine**: sem login, cadastro, dados
  pessoais, pagamento, segredos ou integração com banco/API. CTA sempre para
  `https://app.droidpulse.com.br`. Ver [LOVABLE.md](LOVABLE.md).
- **Dados e sistema ficam na nuvem** (`app/admin/api.droidpulse.com.br`), com
  HTTPS, CORS restrito e PostgreSQL persistente antes de cobrar.
- **Agente local outbound-only**: o PC do operador inicia HTTPS para a API;
  nenhuma porta é publicada e o ADB (5555) só existe na rede interna do
  Docker. Sem port-forward, sem túnel de entrada. Ver [LOCAL-FARM.md](LOCAL-FARM.md).
- Pareamento por código de uso único (~15 min, guardado como HMAC), token do
  nó mostrado uma vez, guardado como HMAC no servidor e em arquivo `0600` no
  PC, com expiração (padrão 90 dias), revogação e rotação pelo admin.
- Escopo por nó: só tarefas de aparelhos atribuídos (`farm_node_id` +
  `local_slot`), licença ativa, lease com expiração e resultado aceito apenas
  do nó que reivindicou. Allowlist de tipos de tarefa; nenhum shell/comando
  arbitrário; alvo ADB derivado do slot, nunca de texto livre da nuvem.
- Incidente no PC (roubo/vazamento): revogue o nó no admin imediatamente,
  gere novo pareamento em hardware limpo e trate contas logadas nos Androids
  como comprometidas até troca de senha/2FA pelo cliente.


## Migração segura entre provedores

Siga [MIGRACAO.md](MIGRACAO.md). Pontos de segurança do cutover:

- Mantenha iguais `DROIDPULSE_SESSION_SIGNING_KEY` e `DROIDPULSE_SECRET_KEY`
  para preservar sessões e campos cifrados; rotação é operação separada.
- Inventário de variáveis nunca imprime valores (`ops/env_inventory.py`).
- Bundle de dados e dump contêm dados pessoais: cifrar, checksum, acesso
  mínimo, apagar cópias temporárias e nunca commitar.
- Congele escrita na janela, faça backup final, restaure em destino isolado,
  confira contagens e só então troque DNS com TTL baixo e rollback ensaiado.
- Farm nodes não precisam de novo pareamento se banco e chaves forem os
  mesmos; revogue imediatamente qualquer nó cuja cópia do banco/token vaze.
- `DROIDPULSE_STRICT_CONFIG=1`, `/ready` verde e smoke pós-cutover são
  critérios mínimos antes de liberar clientes no novo provedor.

## Pacote primordial pós-auditoria (2026-12-29)

- **Sessão por cookie httpOnly** (`dp_admin_session`/`dp_customer_session`,
  SameSite=Lax, Secure em produção): portal não guarda token em
  sessionStorage; mutação autenticada por cookie exige header
  `X-DroidPulse-Client: portal` (CSRF). Header Bearer/X-Admin-Token segue
  aceito para clientes de API/testes. Senha/login do admin inalterados.
- **Rate limit e lockout no banco** (Neon): sobrevivem a restart/sono do
  Render e valem entre instâncias, sem Redis pago.
- **Retenção LGPD automática** (`run_retention`, diária no worker inline ou
  `POST /admin/maintenance/retention`): sessões revogadas/códigos expirados
  removidos, tarefas anonimizadas após 180 dias, tickets fechados e
  auditoria após 365 dias (prazos ajustáveis por
  `DROIDPULSE_RETENTION_*_DAYS`). Pedidos mantidos por retenção legal.
- **Monitoramento/alerta gratuito**: `GET /admin/monitoring` (fila travada,
  falhas 24h, pedidos parados, nós offline, vencimentos), checagem horária
  no worker com alerta deduplicado via webhook HTTPS opcional
  (`DROIDPULSE_ALERT_WEBHOOK_URL`) e/ou e-mail SMTP já configurado
  (`DROIDPULSE_ALERT_EMAIL`); template `ops/monitor-workflow.yml` para
  GitHub Actions avisar por e-mail se health/ready cair.
- **Aviso de vencimento** 7/3/1 dias no portal (`renewal_notice`/`notices`)
  e por e-mail quando SMTP estiver configurado; **comprovante** simples no
  pedido aprovado (`receipt`, IVC Informática — não é nota fiscal).
- **Rotação de chave Fernet (MultiFernet)**: defina
  `DROIDPULSE_SECRET_KEYS=nova,antiga` (1ª cifra, todas decifram), chame
  `POST /admin/maintenance/rotate-encryption`, confira login/2FA/suporte e
  só então remova a antiga. Nunca trocar a chave real sem esse passo.
- **Licenças**: software proprietário (LICENSE) + inventário de terceiros
  em THIRD_PARTY_LICENSES.md (`ops/license_inventory.py`).
- **Restore testado em banco descartável**: `python3 ops/restore-test.py`
  (SQLite cifrado → restaura → integridade+marcador). PostgreSQL/Neon:
  procedimento mensal em ops/BACKUP.md.
