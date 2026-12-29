import Link from 'next/link';
import { LegalSection, PublicShell } from '@/components/public-shell';

export const metadata = { title: 'Uso aceitável — DroidMalha' };

export default function AcceptableUsePage() {
  return (
    <PublicShell
      title="Uso aceitável"
      intro="Regras práticas para usar os aparelhos sem prejudicar outras pessoas, as plataformas ou a farm. Violação pode suspender a licença."
    >
      <div className="space-y-5">
        <LegalSection title="Permitido">
          <ul className="list-disc space-y-2 pl-5">
            <li>Usar os aparelhos do seu plano para suas próprias contas, testes e rotinas legítimas.</li>
            <li>Instalar aplicativos por URL HTTPS de fonte confiável e que você tenha direito de usar.</li>
            <li>Automatizar ações dentro dos limites dos termos das plataformas utilizadas.</li>
          </ul>
        </LegalSection>

        <LegalSection title="Proibido">
          <ul className="list-disc space-y-2 pl-5">
            <li>Spam, fraude, golpes, phishing, contas falsas em massa ou qualquer atividade ilegal.</li>
            <li>Engajamento artificial enganoso (seguidores/curtidas/views comprados ou manipulados) e evasão de banimentos.</li>
            <li>Acessar contas/dados de terceiros sem autorização, ou tentar invadir a farm, a API ou aparelhos de outros clientes.</li>
            <li>Mineração de criptomoedas, ataques de rede, varredura de portas ou sobrecarga intencional da farm/internet.</li>
            <li>Conteúdo que viole direitos autorais, a lei ou os termos dos aplicativos utilizados.</li>
            <li>Compartilhar sua licença/senha para revender acesso sem acordo com o administrador.</li>
          </ul>
        </LegalSection>

        <LegalSection title="Limites técnicos e fiscalização">
          <p>
            A farm tem capacidade estimada limitada; tarefas podem entrar em fila e aparelhos podem ser parados
            para manutenção ou para proteger o hardware. Podemos registrar tarefas e status para operar o serviço,
            investigar abuso e cumprir a lei, conforme a{' '}
            <Link href="/privacidade" className="font-medium text-primary-300 underline-offset-4 hover:underline">
              política de privacidade
            </Link>
            .
          </p>
          <p>
            Em caso de abuso, podemos pausar aparelhos, suspender ou encerrar a licença, e colaborar com
            autoridades quando exigido.
          </p>
        </LegalSection>
      </div>
    </PublicShell>
  );
}
