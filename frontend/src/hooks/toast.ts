/** Minimal toast notifications (success / error / info) via a tiny event bus. */

import { useEffect, useState } from "react";

export interface ToastMessage {
  id: number;
  kind: "success" | "error" | "info";
  text: string;
}

type Listener = (toasts: ToastMessage[]) => void;

let toasts: ToastMessage[] = [];
const listeners = new Set<Listener>();
let nextId = 1;

function emit() {
  for (const listener of listeners) listener([...toasts]);
}

export function pushToast(kind: ToastMessage["kind"], text: string, ttlMs = 5000) {
  const toast: ToastMessage = { id: nextId++, kind, text };
  toasts = [...toasts, toast].slice(-4);
  emit();
  window.setTimeout(() => {
    toasts = toasts.filter((item) => item.id !== toast.id);
    emit();
  }, ttlMs);
}

export function dismissToast(id: number) {
  toasts = toasts.filter((item) => item.id !== id);
  emit();
}

export function useToasts(): ToastMessage[] {
  const [state, setState] = useState<ToastMessage[]>(toasts);
  useEffect(() => {
    listeners.add(setState);
    return () => {
      listeners.delete(setState);
    };
  }, []);
  return state;
}

export const toast = {
  success: (text: string) => pushToast("success", text),
  error: (text: string) => pushToast("error", text, 8000),
  info: (text: string) => pushToast("info", text),
};
