import Link from 'next/link';
import { Smartphone } from 'lucide-react';

/** Casca das páginas públicas (planos e documentos legais). */
export function PublicShell({
  title,
  intro,
  children,
}: {
  title: string;
  intro?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="dp-shell flex min-h-screen flex-col">
      <header className="sticky top-0 z-40 border-b border-white/10 bg-dark-900/85 backdrop-blur">
        <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Link href="/planos" className="flex items-center gap-3" aria-label="DroidPulse — ir para planos">
            <span className="rounded-xl bg-primary-600/20 p-2 text-primary-300">
              <Smartphone aria-hidden="true" className="h-5 w-5" />
            </span>
            <span>
              <span className="block text-lg font-bold leading-tight text-white">DroidPulse</span>
              <span className="block text-xs text-dark-400">Farm Android em casa</span>
            </span>
          </Link>
          <nav aria-label="Navegação pública" className="flex flex-wrap items-center gap-1 text-sm">
            <Link href="/planos" className="rounded-lg px-3 py-2 font-medium text-dark-200 transition-colors hover:bg-dark-700 hover:text-white">
              Planos
            </Link>
            <Link href="/cliente" className="rounded-lg px-3 py-2 font-medium text-dark-200 transition-colors hover:bg-dark-700 hover:text-white">
              Portal do cliente
            </Link>
            <Link href="/" className="dp-btn-primary min-h-0 px-4 py-2">
              Área do administrador
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
        <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">{title}</h1>
        {intro && <p className="mt-3 max-w-3xl leading-relaxed text-dark-300">{intro}</p>}
        <div className="mt-8">{children}</div>
      </main>

      <footer className="border-t border-white/10">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-dark-400 sm:px-6">
          <p>
            DroidPulse, um produto da <strong className="text-dark-200">IVC Informática</strong> — assistência técnica
            em Santana de Parnaíba e região (área de atendimento, sem loja física). Contato:{' '}
            <a href="https://wa.me/5511950299838" className="underline-offset-4 hover:text-white hover:underline">WhatsApp (11) 95029-9838</a>{' '}
            ·{' '}
            <a href="mailto:ivcinformatica2026@gmail.com" className="underline-offset-4 hover:text-white hover:underline">ivcinformatica2026@gmail.com</a>
          </p>
          <nav aria-label="Documentos" className="flex flex-wrap gap-x-4 gap-y-2">
            <Link href="/termos" className="underline-offset-4 hover:text-white hover:underline">
              Termos de uso
            </Link>
            <Link href="/privacidade" className="underline-offset-4 hover:text-white hover:underline">
              Privacidade
            </Link>
            <Link href="/uso-aceitavel" className="underline-offset-4 hover:text-white hover:underline">
              Uso aceitável
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}

export function LegalSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="dp-card p-5 sm:p-6">
      <h2 className="text-lg font-semibold text-white">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-relaxed text-dark-300">{children}</div>
    </section>
  );
}
