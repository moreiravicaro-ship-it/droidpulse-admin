import Link from 'next/link';
import { LegalSection, PublicShell } from '@/components/public-shell';

export const metadata = { title: 'Termos de uso — DroidMalha' };

export default function TermsPage() {
  return (
    <PublicShell
      title="Termos de uso"
      intro="Resumo simples e direto do serviço DroidMalha. Ao criar conta ou assinar um plano, você concorda com estes termos e com o uso aceitável."
    >
      <div className="space-y-5">
        <LegalSection title="1. O que é o serviço">
          <p>
            O DroidMalha disponibiliza aparelhos Android operados a partir de uma farm caseira (hardware do
            administrador, em residência), acessíveis pelo portal do cliente para iniciar/parar aparelhos e enviar
            tarefas, como abrir aplicativos e rolar a tela. O provedor pode ser simulado, VMOS ou redroid local; o
            portal sempre indica qual está ativo.
          </p>
          <p>
            Em <strong>modo simulação</strong>, tarefas são apenas registradas e nenhum Android real é acionado.
            Tela remota ao vivo só existe quando o streaming estiver configurado; o portal mostra um aviso quando
            não estiver.
          </p>
        </LegalSection>

        <LegalSection title="2. Planos, capacidade e disponibilidade">
          <p>
            Os planos vigentes estão em{' '}
            <Link href="/planos" className="font-medium text-primary-300 underline-offset-4 hover:underline">
              /planos
            </Link>
            . A capacidade simultânea da farm é uma <strong>estimativa</strong> (hoje, 3–4 TikTok simultâneos ou
            até 5 apps leves); aparelhos além disso podem ficar em fila/rotação. Por ser uma estrutura caseira,
            quedas de energia, internet ou manutenção podem interromper o serviço, sem garantia de uptime.
          </p>
        </LegalSection>

        <LegalSection title="3. Pedido, pagamento e ativação">
          <p>
            A assinatura começa com um pedido no portal. O pagamento é feito via <strong>Pix manual</strong>, seguindo
            as instruções exibidas no pedido; não há gateway nem confirmação automática. A licença e os aparelhos
            são liberados após a conferência e aprovação do administrador. Pedidos não pagos podem ser cancelados
            ou expirar.
          </p>
          <p>
            A renovação segue o mesmo fluxo (novo pedido/pagamento e aprovação), salvo acordo diferente com o
            administrador. Licenças vencidas ou suspensas podem ter os aparelhos parados até a regularização.
          </p>
        </LegalSection>

        <LegalSection title="4. Sua conta e responsabilidade">
          <p>
            Você é responsável pela sua senha, pelas contas/apps que acessar nos aparelhos e pelo conteúdo das
            tarefas que enviar. O uso deve respeitar a lei e os termos das plataformas utilizadas (por exemplo,
            TikTok), conforme a página de{' '}
            <Link href="/uso-aceitavel" className="font-medium text-primary-300 underline-offset-4 hover:underline">
              uso aceitável
            </Link>
            . O descumprimento pode levar à suspensão ou encerramento da licença, sem reembolso do período já
            utilizado.
          </p>
        </LegalSection>

        <LegalSection title="5. Cancelamento, arrependimento e reembolso">
          <p>
            Você pode cancelar a assinatura a qualquer momento pelo portal do cliente (Assinatura e pedidos). Em
            plano ativo, o cancelamento vale para o fim do período já pago, sem renovação e sem multa.
          </p>
          <p>
            <strong>Direito de arrependimento (CDC, art. 49):</strong> como a contratação é feita fora de loja
            física, você tem <strong>7 dias corridos</strong>, contados da contratação, para desistir e receber o
            valor pago de volta, sem precisar justificar. Para exercer, fale com o suporte pelo WhatsApp (11)
            95029-9838 ou pelo e-mail ivcinformatica2026@gmail.com; a devolução é feita pelo mesmo meio de
            pagamento (Pix), após a conferência do pedido.
          </p>
          <p>
            Fora do prazo de arrependimento, o cancelamento encerra a renovação e o acesso continua até o fim do
            período pago, sem reembolso proporcional do período já utilizado, salvo falha do serviço imputável ao
            fornecedor, caso em que avaliamos a devolução proporcional.
          </p>
        </LegalSection>

        <LegalSection title="6. Quem fornece o serviço">
          <p>
            O DroidMalha é um produto da <strong>IVC Informática</strong>, assistência técnica com atendimento em
            Santana de Parnaíba e região (empresa de área de atendimento, sem loja física). Contato formal:
            WhatsApp (11) 95029-9838 e e-mail ivcinformatica2026@gmail.com. Estes termos não substituem os
            direitos garantidos pelo Código de Defesa do Consumidor.
          </p>
        </LegalSection>

        <LegalSection title="7. Transparência sobre IA">
          <p>
            Parte dos vídeos e imagens de divulgação da IVC Informática é gerada com ajuda de inteligência
            artificial e revisada por uma pessoa antes de publicar. Isso não altera o serviço contratado: o
            atendimento é humano e nenhuma promessa de resultado é feita por conteúdo gerado por IA.
          </p>
        </LegalSection>

        <LegalSection title="8. Limitações e alterações">
          <p>
            O serviço é fornecido “como está”, dentro da capacidade estimada da farm. Não nos responsabilizamos por
            banimentos, restrições ou perdas decorrentes do uso que você fizer das plataformas de terceiros. Estes
            termos podem ser atualizados; mudanças relevantes serão comunicadas no portal.
          </p>
        </LegalSection>
      </div>
    </PublicShell>
  );
}
