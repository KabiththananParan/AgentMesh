import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";

import { readableError } from "@/api/client";
import { useAuth } from "@/auth/AuthProvider";
import { AppShell, type PageKey } from "@/components/AppShell";
import type {
  AskConfirmation,
  ConfirmationRequest,
  NoticeKind,
  Notify,
} from "@/components/actions";
import { ConfirmDialog, LoadingPanel } from "@/components/ui";
import { AgentsView } from "@/features/agents/AgentsView";
import { LoginPage } from "@/features/auth/LoginPage";
import { DashboardView } from "@/features/dashboard/DashboardView";
import { ExecutionsView } from "@/features/executions/ExecutionsView";
import { TasksView } from "@/features/tasks/TasksView";
import { TrustSecurityView } from "@/features/trust/TrustSecurityView";
import type { ReactNode } from "react";

interface Notice {
  message: string;
  kind: NoticeKind;
}

function AuthenticatedApp() {
  const { user, ready, logout } = useAuth();
  const [activePage, setActivePage] = useState<PageKey>("overview");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmation, setConfirmation] =
    useState<ConfirmationRequest | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const notify: Notify = useCallback((message, kind = "success") => {
    setNotice({ message, kind });
  }, []);
  const askConfirmation: AskConfirmation = useCallback((request) => {
    setConfirmation(request);
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 5_000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  async function confirmAction() {
    if (!confirmation || confirmBusy) return;
    setConfirmBusy(true);
    try {
      await confirmation.onConfirm();
      setConfirmation(null);
    } catch (error) {
      notify(readableError(error), "error");
    } finally {
      setConfirmBusy(false);
    }
  }

  if (!ready) {
    return (
      <div className="full-page-loading">
        <LoadingPanel label="Restoring your session…" />
      </div>
    );
  }
  if (!user) return <LoginPage />;

  let page: ReactNode;
  switch (activePage) {
    case "agents":
      page = (
        <AgentsView
          askConfirmation={askConfirmation}
          notify={notify}
        />
      );
      break;
    case "tasks":
      page = (
        <TasksView
          askConfirmation={askConfirmation}
          notify={notify}
        />
      );
      break;
    case "executions":
      page = (
        <ExecutionsView
          askConfirmation={askConfirmation}
          notify={notify}
        />
      );
      break;
    case "trust":
      page = <TrustSecurityView />;
      break;
    default:
      page = <DashboardView onNavigate={setActivePage} />;
  }

  return (
    <>
      <AppShell
        activePage={activePage}
        onNavigate={setActivePage}
        onLogout={logout}
        user={user}
      >
        {page}
      </AppShell>
      {notice && (
        <div
          className={`toast toast--${notice.kind}`}
          role={notice.kind === "error" ? "alert" : "status"}
        >
          {notice.kind === "error" ? (
            <AlertCircle size={17} />
          ) : (
            <CheckCircle2 size={17} />
          )}
          <span>{notice.message}</span>
          <button
            aria-label="Dismiss notification"
            className="icon-button"
            onClick={() => setNotice(null)}
            type="button"
          >
            <X size={15} />
          </button>
        </div>
      )}
      {confirmation && (
        <ConfirmDialog
          busy={confirmBusy}
          confirmLabel={confirmation.confirmLabel}
          danger={confirmation.danger}
          description={confirmation.description}
          onCancel={() => {
            if (!confirmBusy) setConfirmation(null);
          }}
          onConfirm={() => void confirmAction()}
          title={confirmation.title}
        />
      )}
    </>
  );
}

export function App() {
  return <AuthenticatedApp />;
}
