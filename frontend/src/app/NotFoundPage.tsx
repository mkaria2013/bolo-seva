import { useI18n } from "@/i18n";
import { Link } from "@/app/router";
import { Logo } from "@/components/ui/Logo";

export function NotFoundPage() {
  const { m } = useI18n();
  return (
    <main className="grid min-h-dvh place-items-center bg-band px-4 py-[max(1.5rem,env(safe-area-inset-top,0px))] text-band-fg">
      <div className="grid max-w-md justify-items-center gap-4 text-center">
        <Logo />
        <h1 className="text-[clamp(1.875rem,8vw,2.25rem)] font-bold leading-tight">{m.notFound.title}</h1>
        <p className="text-band-muted">{m.notFound.body}</p>
        <Link to="/" className="inline-flex min-h-12 items-center rounded-xl bg-coral px-5 font-semibold text-navy">{m.notFound.home}</Link>
      </div>
    </main>
  );
}
