import { LegalSection, PublicShell } from '@/components/public-shell';

export const metadata = { title: 'Privacidade — DroidPulse' };

export default function PrivacyPage() {
  return (
    <PublicShell
      title="Privacidade"
      intro="O que coletamos, por quê, e como pedir acesso ou exclusão dos seus dados, em linguagem simples e alinhado à LGPD."
    >
      <div className="space-y-5">
        <LegalSection title="Dados que tratamos">
          <ul className="list-disc space-y-2 pl-5">
            <li><strong>Conta:</strong> nome e telefone opcionais, e-mail e senha (guardada somente como hash).</li>
            <li><strong>Licença e pedidos:</strong> plano, aparelhos, vencimento, status do pedido e da aprovação.</li>
            <li><strong>Uso:</strong> tarefas enviadas, status, horários, consumo registrado (dados/horas) e registros técnicos (logs) para operar e depurar a farm.</li>
            <li><strong>Pagamento:</strong> confirmação manual do Pix feita pelo administrador; não coletamos CPF, documento ou cartão; pagamento automático, quando existir, fica em gateway especializado.</li>
          </ul>
        </LegalSection>

        <LegalSection title="Para que usamos">
          <p>
            Para criar e manter sua conta, provisionar aparelhos, executar as tarefas que você pede, aprovar
            pedidos, dar suporte, prevenir abuso/fraude e cumprir obrigações legais. Não vendemos seus dados nem os
            usamos para publicidade de terceiros.
          </p>
        </LegalSection>

        <LegalSection title="Compartilhamento">
          <p>
            Operadores necessários à operação, apenas na medida necessária para prestar o serviço, sob os termos
            públicos de cada provedor (não afirmamos contrato/DPA específico além desses termos):
          </p>
          <ul className="list-disc space-y-2 pl-5">
            <li><strong>Render</strong> — hospedagem do portal do cliente e da API.</li>
            <li><strong>Neon</strong> — banco de dados PostgreSQL (contas, pedidos, licenças, tarefas).</li>
            <li><strong>Lovable</strong> — vitrine pública institucional, sem login e sem dados pessoais.</li>
            <li><strong>Provedor de aparelhos</strong> (ex.: VMOS), somente quando contratado e ativado.</li>
            <li><strong>GitHub</strong> — código-fonte e backup cifrado do banco (arquivo cifrado, acesso restrito).</li>
          </ul>
          <p>
            Em modo simulação, nenhum aparelho externo é acionado. Bases legais (LGPD, art. 7º): execução do
            contrato (conta, licença, tarefas), obrigação legal (registros de pagamento) e legítimo interesse
            (segurança e prevenção de abuso).
          </p>
          <p>
            Não insira senhas de terceiros, documentos ou dados sensíveis nas tarefas. As contas que você acessar
            nos aparelhos são de sua responsabilidade.
          </p>
        </LegalSection>

        <LegalSection title="Retenção e segurança">
          <p>
            Mantemos os dados enquanto sua conta/licença estiver ativa e pelo prazo necessário para obrigações
            legais e registros de pagamento. Aplicamos controles razoáveis de acesso (autenticação, separação entre
            clientes e painel administrativo restrito).
          </p>
        </LegalSection>

        <LegalSection title="Inteligência artificial">
          <p>
            Parte do conteúdo de divulgação da IVC Informática (vídeos e imagens nas redes) é produzida com ajuda
            de inteligência artificial e revisada por uma pessoa antes de publicar. Seus dados de conta não são
            usados para treinar modelos de IA de terceiros. O atendimento e os serviços são prestados por pessoa
            real.
          </p>
        </LegalSection>

        <LegalSection title="Cookies e armazenamento local">
          <p>
            Não usamos cookies de rastreio ou publicidade. O portal usa apenas um cookie de sessão httpOnly
            (que o JavaScript da página não consegue ler) para manter você conectado com segurança; ele expira
            sozinho e é apagado ao sair. Prazos de retenção: tarefas anonimizadas após 180 dias, tickets
            fechados e registros de auditoria expurgados após 365 dias, sessões revogadas e códigos expirados
            removidos na manutenção diária; pedidos são mantidos pelo período legal aplicável.
          </p>
        </LegalSection>

        <LegalSection title="Seus direitos">
          <p>
            Você pode exportar seus dados e pedir acesso, correção ou exclusão pelo portal/suporte, bem como
            informações sobre o tratamento — direto no portal, em Perfil e configurações (exportar/excluir), ou
            pelo canal de privacidade da IVC Informática: ivcinformatica2026@gmail.com / WhatsApp (11) 95029-9838.
            A exclusão encerra a conta e remove/anonimiza dados pessoais, ressalvados registros mínimos que a lei
            exija manter. Nunca envie CPF, documento, cartão, senha ou código de autenticação pelo suporte.
          </p>
        </LegalSection>
      </div>
    </PublicShell>
  );
}
