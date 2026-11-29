import { api, ApiError } from "@/lib/api";
import type { CapabilityMode } from "@/lib/contracts";
import { useAsync } from "@/lib/useAsync";
import { Icon } from "@/components/ui/Icon";
import { Pill, type Tone } from "@/components/ui/Pill";
import { useI18n } from "@/i18n";

const TONE: Record<CapabilityMode, Tone> = { keyless: "ok", local_key: "now", key_not_set: "off" };

/** Live capability list from GET /api/status (work-orders task C1.4). Shown on dark bands. */
export function SetupStatus() {
  const { m } = useI18n();
  const { state, retry } = useAsync((signal) => api.status(signal));
  const modeLabel: Record<CapabilityMode, string> = { keyless: m.status.offline, local_key: m.status.localKey, key_not_set: m.status.keyNotSet };

  return (
    <details className="group rounded-card border border-band-fg/15 bg-band-2/60 p-4 text-band-fg">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-sm">
        <Icon name="shield" size={18} />
        <span className="font-semibold">{m.status.title}</span>
        {state.status === "ok" && <Pill tone={state.data.keyless ? "ok" : "now"}>{state.data.keyless ? m.status.allKeyless : m.status.someKeys}</Pill>}
        <Icon name="plus" size={16} className="ml-auto transition-transform group-open:rotate-45" />
      </summary>

      {state.status === "loading" && <p className="mt-3 text-sm text-band-muted">{m.common.loading}</p>}
      {state.status === "error" && (
        <p className="mt-3 flex flex-wrap items-center gap-3 text-sm text-band-muted">
          {state.error instanceof ApiError && state.error.code === "network_error" ? m.status.demoCopy : m.status.unreachable}
          <button type="button" onClick={retry} className="underline underline-offset-4">{m.common.retry}</button>
        </p>
      )}
      {state.status === "ok" && (
        <>
          <ul className="mt-3 grid gap-1.5 text-sm sm:grid-cols-2 sm:gap-x-6">
            {state.data.capabilities.map((c) => (
              <li key={c.capability} className="flex items-center justify-between gap-3">
                <span>
                  {m.status.caps[c.capability]} <span className="text-band-muted">· {c.active_provider ?? "—"}</span>
                </span>
                <Pill tone={TONE[c.mode]}>{modeLabel[c.mode]}</Pill>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-band-muted">
            {m.status.packs}: <span className="font-mono">{state.data.form_packs.loaded.join(", ") || "—"}</span> · v{state.data.version}
          </p>
        </>
      )}
    </details>
  );
}
