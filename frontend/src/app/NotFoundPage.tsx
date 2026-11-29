import { useI18n } from "@/i18n";
import { Link } from "@/app/router";
import { Logo } from "@/components/ui/Logo";

export function NotFoundPage() {
  const { m } = useI18n();
  return (
    <main className="grid min-h-screen place-items-center bg-band px-4 text-band-fg">
      <div className="grid justify-items-center gap-4 text-center">
        <Logo />
        <h1 className="text-4xl font-bold">{m.notFound.title}</h1>
        <p className="text-band-muted">{m.notFound.body}</p>
        <Link to="/" className="rounded-xl bg-coral px-5 py-3 font-semibold text-navy">{m.notFound.home}</Link>
      </div>
    </main>
  );
}
