import { useReducedMotion } from "motion/react";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { rememberSession } from "@/lib/callLog";
import type { LanguageCode } from "@/lib/contracts";
import { initialState, reducer, type Action, type Source } from "@/features/desk/conversation/reducer";
import { liveInitial, liveReducer } from "@/features/desk/conversation/live";

/** Delay before the agent answers, so a reply reads as a turn, not a jump. */
const TURN_MS = 650;
/** Fetch timing from docs/design-rules.md: try the official link for up to 2 s, then use the bundled copy. */
const LINK_MS = 1100;
const BUNDLE_MS = 1000;

/**
 * Wraps the pure conversation reducer with its time-based effects:
 * a short "thinking" pause before each agent turn, and the form fetch.
 */
export function useConversation() {
  const reduce = useReducedMotion();
  const [state, dispatch] = useReducer(reducer, initialState);
  const [busy, setBusy] = useState(false);
  const timers = useRef<number[]>([]);

  const later = useCallback((fn: () => void, ms: number) => {
    timers.current.push(window.setTimeout(fn, reduce ? 0 : ms));
  }, [reduce]);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  /** Turn-taking actions get the thinking pause; everything else applies at once. */
  const act = useCallback((a: Action) => {
    if (a.type === "next" || a.type === "side") {
      setBusy(true);
      later(() => {
        dispatch(a);
        setBusy(false);
      }, TURN_MS);
      return;
    }
    if (a.type === "reset") {
      timers.current.forEach(clearTimeout);
      timers.current = [];
      setBusy(false);
    }
    dispatch(a);
  }, [later]);

  // Form fetch: official link → bundled copy → open.
  useEffect(() => {
    if (state.fetch !== 1) return;
    later(() => dispatch({ type: "fetch", phase: 2 }), LINK_MS);
    later(() => dispatch({ type: "fetch", phase: 3 }), LINK_MS + BUNDLE_MS);
  }, [state.fetch, later]);

  return { state, busy, act };
}

/**
 * The desk's conversation: the conversation engine's live engine when the backend is there,
 * the scripted demo when it is not (a static host such as Vercel).
 * The choice is made once, when the conversation starts.
 */
export function useDeskConversation() {
  const demo = useConversation();
  const [live, dispatchLive] = useReducer(liveReducer, liveInitial);
  const [mode, setMode] = useState<"demo" | "live">("demo");
  const [liveBusy, setLiveBusy] = useState(false);
  const session = useRef<string | null>(null);
  const inflight = useRef<AbortController | null>(null);

  /** Which form and service the engine has chosen. The turn reply does not say; the session view does. */
  const syncSession = useCallback(async (id: string, signal?: AbortSignal) => {
    try {
      dispatchLive({ type: "liveSession", view: await api.session(id, signal) });
    } catch {
      /* keep what we have; the next turn tries again */
    }
  }, []);

  const startLive = useCallback(async (forceDemo = false, language?: LanguageCode, preset?: { form_id: string; service_id?: string } | null): Promise<void> => {
    inflight.current?.abort();
    session.current = null;
    if (!forceDemo) {
      const ctrl = new AbortController();
      inflight.current = ctrl;
      setLiveBusy(true);
      try {
        const res = await api.createSession({ ...(language ? { language } : {}), ...(preset ?? {}) }, ctrl.signal);
        session.current = res.session_id;
        rememberSession(res.session_id);
        dispatchLive({ type: "liveOpen", res });
        setMode("live");
        // The bank and service buttons come from the form packs on the server.
        api.forms().then((forms) => dispatchLive({ type: "liveForms", forms })).catch(() => undefined);
        await syncSession(res.session_id, ctrl.signal);
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        // No backend (or no sessions API yet): fall through to the demo.
      } finally {
        setLiveBusy(false);
      }
    }
    setMode("demo");
    demo.act({ type: "reset" });
    demo.act({ type: "start" });
  }, [demo, syncSession]);

  /** Send one answer to the engine (live mode). */
  const send = useCallback(async (text: string, source: Source) => {
    const id = session.current;
    const clean = text.trim();
    if (!id || !clean) return;
    dispatchLive({ type: "liveUser", text: clean, source });
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setLiveBusy(true);
    try {
      const res = await api.turn(id, { text: clean, source: source === "voice" ? "voice" : "typed", language_hint: live.language }, ctrl.signal);
      dispatchLive({ type: "liveReply", res });
      await syncSession(id, ctrl.signal);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      // Say what actually went wrong: a retry helps only when the server was unreachable.
      const status = err instanceof ApiError ? err.status : 0;
      const text =
        status === 404
          ? { gu: "આ વાતચીત સર્વર પર મળી નહીં. 'નવો ગ્રાહક' દબાવીને ફરી શરૂ કરો.", en: "This conversation is no longer on the server. Press 'Next customer' to start again.", hi: "यह बातचीत सर्वर पर नहीं मिली। 'नया ग्राहक' दबाकर फिर शुरू करें।" }
          : status === 422 || status === 413
            ? { gu: "આ જવાબ ઘણો લાંબો છે. ટૂંકો જવાબ આપો.", en: "That answer is too long. Please give a shorter one.", hi: "यह जवाब बहुत लंबा है। छोटा जवाब दें।" }
            : { gu: "સર્વર સુધી પહોંચાયું નહીં. ફરી પ્રયત્ન કરો.", en: "Could not reach the server. Please try again.", hi: "सर्वर तक नहीं पहुँचे। फिर कोशिश करें।" };
      dispatchLive({ type: "liveFail", text });
    } finally {
      setLiveBusy(false);
    }
  }, [live.language, syncSession]);

  /**
   * A turn that already ran on the voice socket (/ws/voice, only with `?voice=ws`):
   * show what was heard and apply the engine's reply, exactly as `send` does after its REST call.
   */
  const applyVoiceTurn = useCallback(async (heard: string, res: import("@/lib/contracts").TurnResponse) => {
    const id = session.current;
    if (!id) return;
    if (heard.trim()) dispatchLive({ type: "liveUser", text: heard.trim(), source: "voice" });
    dispatchLive({ type: "liveReply", res });
    await syncSession(id);
  }, [syncSession]);

  /** Shared actions (explain switch, explanation cards) go to whichever engine is running. */
  const act = useCallback((a: Action) => (mode === "live" ? dispatchLive(a) : demo.act(a)), [mode, demo]);

  /** Change the conversation language (B's POST /language). The engine locks it. */
  const setLanguage = useCallback(async (language: LanguageCode) => {
    const id = session.current;
    if (mode !== "live" || !id) return;
    try {
      await api.setLanguage(id, language);
      dispatchLive({ type: "liveLanguage", language });
    } catch {
      /* the badge stays as it was */
    }
  }, [mode]);

  useEffect(() => () => inflight.current?.abort(), []);

  return {
    mode,
    /** The live session id, for the PDF download. Read it when the user clicks. */
    sessionRef: session,
    state: mode === "live" ? live : demo.state,
    busy: mode === "live" ? liveBusy : demo.busy,
    act,
    send,
    applyVoiceTurn,
    start: startLive,
    setLanguage,
  };
}
