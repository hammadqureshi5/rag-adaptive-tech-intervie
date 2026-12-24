import { useCallback, useEffect, useRef, useState } from "react";
import { candidateApi } from "@/api/candidate";
import { ApiError } from "@/api/client";

export const AUTOSAVE_MS = 3000;
export type SaveStatus = "idle" | "unsaved" | "saved" | "offline";

const key = (questionId: string) => `draft:${questionId}`;

function readLocal(questionId: string): string | null {
  try {
    return sessionStorage.getItem(key(questionId));
  } catch {
    return null;
  }
}

function writeLocal(questionId: string, text: string | null) {
  try {
    if (text === null) sessionStorage.removeItem(key(questionId));
    else sessionStorage.setItem(key(questionId), text);
  } catch {
    // Storage can be blocked or full; the server copy still works.
  }
}

/**
 * Answer text that survives a refresh or lost connection: every keystroke goes to this
 * tab's storage, and changes go to the server every few seconds and when the tab is hidden.
 */
export function useDraft(token: string, questionId: string, serverDraft: string) {
  const [text, setTextState] = useState(() => readLocal(questionId) ?? serverDraft);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const latest = useRef(text);
  const saved = useRef(serverDraft);
  const busy = useRef(false);
  const closed = useRef(false);

  const setText = useCallback(
    (value: string) => {
      latest.current = value;
      setTextState(value);
      writeLocal(questionId, value);
      setStatus("unsaved");
    },
    [questionId],
  );

  const flush = useCallback(async () => {
    if (busy.current || closed.current || latest.current === saved.current) return;
    const sending = latest.current;
    busy.current = true;
    try {
      await candidateApi.saveDraft(token, questionId, sending);
      saved.current = sending;
      setStatus(latest.current === sending ? "saved" : "unsaved");
    } catch (error) {
      // 409: the question was answered meanwhile (for example in another tab).
      if (!(error instanceof ApiError && error.status === 409)) setStatus("offline");
    } finally {
      busy.current = false;
    }
  }, [token, questionId]);

  useEffect(() => {
    const timer = setInterval(flush, AUTOSAVE_MS);
    const onHide = () => document.visibilityState === "hidden" && void flush();
    document.addEventListener("visibilitychange", onHide);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [flush]);

  /** Stop saving while an answer is being submitted; reopen if that fails. */
  const setClosed = useCallback((value: boolean) => void (closed.current = value), []);
  const clear = useCallback(() => writeLocal(questionId, null), [questionId]);

  return { text, setText, status, setClosed, clear };
}
