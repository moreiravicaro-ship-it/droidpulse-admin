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
            <li><strong>Conta:</strong> nome (opcional), e-mail e senha (guardada de forma protegida/hash).</li>
            <li><strong>Licença e pedidos:</strong> plano, aparelhos, vencimento, status do pedido e da aprovação.</li>
            <li><strong>Uso:</strong> tarefas enviadas, status, horários, consumo registrado (dados/horas) e registros técnicos (logs) para operar e depurar a farm.</li>
            <li><strong>Pagamento:</strong> confirmação manual do Pix feita pelo administrador; não coletamos dados de cartão nem usamos gateway.</li>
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
            Dados podem passar por provedores necessários à operação (por exemplo, VMOS, quando contratado, ou
            serviços de hospedagem da API/portal), apenas na medida necessária para prestar o serviço. Em modo
            simulação, nenhum aparelho externo é acionado.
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

        <LegalSection title="Seus direitos">
          <p>
            Você pode pedir acesso, correção ou exclusão dos seus dados, bem como informações sobre o tratamento,
            pelo canal de suporte indicado no portal do cliente. Pedidos de exclusão podem encerrar a conta e a
            licença associada, ressalvados registros que a lei exija manter.
          </p>
        </LegalSection>
      </div>
    </PublicShell>
  );
}
