import { useReducedMotion } from "motion/react";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { initialState, reducer, type Action } from "@/features/desk/conversation/reducer";

/** Delay before the agent answers, so a reply reads as a turn, not a jump. */
const TURN_MS = 650;
/** Fetch timing from PLAN.md: try the official link for up to 2 s, then use the bundled copy. */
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
