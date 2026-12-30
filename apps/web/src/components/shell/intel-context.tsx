"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";

const emptySubscribe = () => () => {};
import { IntelPayload, RunStatus } from "@/types/apila";
import {
  ApiMe,
  ApiProduct,
  ApiRun,
  clearCachedToken,
  fetchDossiers,
  fetchHealth,
  fetchMe,
  fetchProducts,
  fetchRuns,
  getDevToken,
  HealthResponse,
} from "@/lib/api-client";

interface ToastItem {
  id: string;
  title: string;
  tone: "info" | "success" | "warning" | "error";
}

export type BackendState = "checking" | "live" | "demo";
export type NavMode = "simple" | "admin";
export type ThemeMode = "dark" | "light";

interface IntelContextValue {
  intel: IntelPayload;
  openIntel: (payload: IntelPayload) => void;
  closeIntel: () => void;
  commandOpen: boolean;
  setCommandOpen: (open: boolean) => void;
  onboardingOpen: boolean;
  setOnboardingOpen: (open: boolean) => void;
  activeRunStatus: RunStatus;
  setActiveRunStatus: (status: RunStatus) => void;
  latestRunCode: string | null;
  setLatestRunCode: (code: string | null) => void;
  latestDossierId: string | null;
  setLatestDossierId: (id: string | null) => void;
  selectedProductCode: string;
  setSelectedProductCode: (code: string) => void;
  apiProducts: ApiProduct[];
  activeProduct: ApiProduct | null;
  openConflictsCount: number | null;
  openGapsCount: number | null;
  currentUser: ApiMe | null;
  liveRuns: ApiRun[];
  navMode: NavMode;
  setNavMode: (mode: NavMode) => void;
  theme: ThemeMode;
  setTheme: (mode: ThemeMode) => void;
  toggleTheme: () => void;
  pushToast: (title: string, tone?: ToastItem["tone"]) => void;
  toasts: ToastItem[];
  backendState: BackendState;
  health: HealthResponse | null;
  authReady: boolean;
  refreshBackend: () => Promise<void>;
  resetSession: () => Promise<void>;
}

const IntelContext = createContext<IntelContextValue | null>(null);

function applyThemeToDom(mode: ThemeMode) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.setAttribute("data-theme", mode);
  if (mode === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}

export function IntelProvider({ children }: { children: React.ReactNode }) {
  const [intel, setIntel] = useState<IntelPayload>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const [onboardingOpen, setOnboardingOpen] = useState(false);
  const [activeRunStatus, setActiveRunStatus] = useState<RunStatus>("pending");
  const [latestRunCode, setLatestRunCode] = useState<string | null>(null);
  const [latestDossierId, setLatestDossierId] = useState<string | null>(null);
  const [selectedProductCode, setSelectedProductCodeState] =
    useState<string>("PAY-CORE");
  const [apiProducts, setApiProducts] = useState<ApiProduct[]>([]);
  const [liveRuns, setLiveRuns] = useState<ApiRun[]>([]);
  const [currentUser, setCurrentUser] = useState<ApiMe | null>(null);
  const [navMode, setNavModeState] = useState<NavMode>("simple");
  const [theme, setThemeState] = useState<ThemeMode>("dark");
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [backendState, setBackendState] = useState<BackendState>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const hydrated = useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false
  );

  // Hydrate persisted UX preferences after mount once AppShell has atomically hydrated.
  useEffect(() => {
    const id = window.setTimeout(() => {
      try {
        const savedProd = window.localStorage.getItem("apila.product");
        if (savedProd) setSelectedProductCodeState(savedProd);
        const savedMode = window.localStorage.getItem("apila.navMode");
        if (savedMode === "admin" || savedMode === "simple") {
          setNavModeState(savedMode);
        }
        const savedTheme = window.localStorage.getItem("apila.theme");
        if (savedTheme === "light" || savedTheme === "dark") {
          setThemeState(savedTheme);
          applyThemeToDom(savedTheme);
        }
      } catch {
        // ignore storage errors
      }
    }, 0);
    return () => window.clearTimeout(id);
  }, []);

  const setSelectedProductCode = useCallback((code: string) => {
    const normalized = (code || "PAY-CORE").toUpperCase();
    setSelectedProductCodeState(normalized);
    try {
      window.localStorage.setItem("apila.product", normalized);
    } catch {
      // ignore
    }
  }, []);

  const setNavMode = useCallback((mode: NavMode) => {
    setNavModeState(mode);
    try {
      window.localStorage.setItem("apila.navMode", mode);
    } catch {
      // ignore
    }
  }, []);

  const setTheme = useCallback((mode: ThemeMode) => {
    setThemeState(mode);
    applyThemeToDom(mode);
    try {
      window.localStorage.setItem("apila.theme", mode);
    } catch {
      // ignore
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => {
      const next: ThemeMode = prev === "dark" ? "light" : "dark";
      applyThemeToDom(next);
      try {
        window.localStorage.setItem("apila.theme", next);
      } catch {
        // ignore
      }
      return next;
    });
  }, []);

  const openIntel = useCallback((payload: IntelPayload) => {
    setIntel(payload);
  }, []);

  const closeIntel = useCallback(() => {
    setIntel(null);
  }, []);

  const pushToast = useCallback(
    (title: string, tone: ToastItem["tone"] = "info") => {
      const id = `${Date.now()}-${Math.random()}`;
      setToasts((prev) => [...prev.slice(-3), { id, title, tone }]);
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, 4200);
    },
    []
  );

  const refreshBackend = useCallback(async () => {
    setBackendState("checking");
    try {
      const h = await fetchHealth();
      setHealth(h);
      if (h.auth_mode === "dev_jwt") {
        await getDevToken();
        const [meRes, runsRes, prodsRes] = await Promise.allSettled([
          fetchMe(),
          fetchRuns(),
          fetchProducts(),
        ]);
        if (meRes.status === "fulfilled") {
          setCurrentUser(meRes.value);
        }
        if (runsRes.status === "fulfilled") {
          setLiveRuns(runsRes.value);
        }
        if (prodsRes.status === "fulfilled" && prodsRes.value.length > 0) {
          const seen = new Set<string>();
          const unique = prodsRes.value.filter((p) => {
            if (seen.has(p.code)) return false;
            seen.add(p.code);
            return true;
          });
          setApiProducts(unique);
        }
        setAuthReady(true);
      } else {
        setAuthReady(false);
        setCurrentUser(null);
      }
      setBackendState("live");
    } catch {
      setHealth(null);
      setAuthReady(false);
      setCurrentUser(null);
      setBackendState("demo");
    }
  }, []);

  const resetSession = useCallback(async () => {
    clearCachedToken();
    setAuthReady(false);
    setCurrentUser(null);
    await refreshBackend();
  }, [refreshBackend]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void refreshBackend();
    }, 0);
    return () => window.clearTimeout(id);
  }, [refreshBackend]);

  const activeProduct =
    apiProducts.find((p) => p.code === selectedProductCode) ?? null;

  const derivedRun = authReady
    ? liveRuns.find((r) => r.product_code === selectedProductCode) ?? null
    : null;
  const derivedLatestRunCode = derivedRun
    ? derivedRun.run_code
    : activeProduct?.latest_run_code ?? null;
  const validStatuses = new Set<string>([
    "pending",
    "running",
    "paused",
    "completed",
    "completed_with_warnings",
    "failed",
    "cancelled",
    "awaiting_approval",
  ]);
  const derivedActiveRunStatus: RunStatus =
    derivedRun && validStatuses.has(derivedRun.status)
      ? (derivedRun.status as RunStatus)
      : "pending";
  const resolvedLatestRunCode = latestRunCode ?? derivedLatestRunCode;
  const resolvedActiveRunStatus: RunStatus =
    activeRunStatus !== "pending" ? activeRunStatus : derivedActiveRunStatus;

  // Keep latestDossierId strictly aligned with the selected product (never leak another product's dossier)
  useEffect(() => {
    if (!authReady) return;
    let active = true;
    void fetchDossiers(selectedProductCode, 1)
      .then((rows) => {
        if (!active) return;
        setLatestDossierId(rows.length > 0 ? rows[0].id : null);
      })
      .catch(() => {
        if (active) setLatestDossierId(null);
      });
    return () => {
      active = false;
    };
  }, [authReady, selectedProductCode]);

  const openConflictsCount =
    activeProduct && typeof activeProduct.open_conflicts === "number"
      ? activeProduct.open_conflicts
      : null;
  const openGapsCount =
    activeProduct && typeof activeProduct.open_gaps === "number"
      ? activeProduct.open_gaps
      : null;

  return (
    <IntelContext.Provider
      value={{
        intel,
        openIntel,
        closeIntel,
        commandOpen,
        setCommandOpen,
        onboardingOpen,
        setOnboardingOpen,
        activeRunStatus: resolvedActiveRunStatus,
        setActiveRunStatus,
        latestRunCode: resolvedLatestRunCode,
        setLatestRunCode,
        latestDossierId,
        setLatestDossierId,
        selectedProductCode,
        setSelectedProductCode,
        apiProducts,
        activeProduct,
        openConflictsCount,
        openGapsCount,
        currentUser,
        liveRuns,
        navMode,
        setNavMode,
        theme,
        setTheme,
        toggleTheme,
        pushToast,
        toasts,
        backendState: hydrated ? backendState : "checking",
        health,
        authReady,
        refreshBackend,
        resetSession,
      }}
    >
      {children}
    </IntelContext.Provider>
  );
}

export function useIntel() {
  const ctx = useContext(IntelContext);
  if (!ctx) {
    throw new Error("useIntel must be used within IntelProvider");
  }
  return ctx;
}
