import { Icon } from "@/components/ui/Icon";
import { useI18n } from "@/i18n";
import { useOfflineKind } from "@/lib/online";

/** A plain line when the internet is gone, saying only what really still works (lib/online.ts). */
export function OfflineBanner() {
  const { m } = useI18n();
  const kind = useOfflineKind();
  if (kind === "online") return null;
  return (
    <p role="status" className="flex items-start gap-2 border-b border-warn bg-warn-soft px-3 py-2 text-[.95rem] font-semibold leading-snug text-warn sm:px-4 sm:text-base">
      <Icon name="info" size={20} className="mt-0.5 shrink-0" />
      <span className="min-w-0">{kind === "typingWorks" ? m.pwa.offlineTyping : m.pwa.offline}</span>
    </p>
  );
}
