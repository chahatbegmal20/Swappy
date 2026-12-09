"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useRef, type ReactNode } from "react";
import { api } from "./api";
import { endSession, sessionInvalid, touchActivity } from "./session";
import { useAuthStore } from "./store";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 1000,
      retry: 1,
    },
  },
});

function AuthLoader() {
  const setUser = useAuthStore((s) => s.setUser);
  const setAuthChecked = useAuthStore((s) => s.setAuthChecked);
  const loaded = useRef(false);

  useEffect(() => {
    if (loaded.current) return;
    loaded.current = true;

    const token = api.getToken();
    if (!token || sessionInvalid(token)) {
      if (token) endSession();
      else setAuthChecked(true);
      return;
    }

    touchActivity();
    api
      .getMe()
      .then((user) => setUser(user))
      .catch(() => {
        endSession();
      });
  }, [setUser, setAuthChecked]);

  useEffect(() => {
    const events = ["pointerdown", "keydown", "scroll"] as const;
    const onActivity = () => {
      const token = api.getToken();
      if (!token) return;
      if (sessionInvalid(token)) {
        endSession();
        return;
      }
      touchActivity();
    };
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      const token = api.getToken();
      if (token && sessionInvalid(token)) endSession();
    };
    const timer = window.setInterval(() => {
      const token = api.getToken();
      if (token && sessionInvalid(token)) endSession();
    }, 20_000);

    for (const event of events) {
      window.addEventListener(event, onActivity, { passive: true });
    }
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      window.clearInterval(timer);
      for (const event of events) window.removeEventListener(event, onActivity);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  return null;
}

export function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthLoader />
      {children}
    </QueryClientProvider>
  );
}
