import { useState, type ReactNode } from "react";
import {
  Activity,
  Bot,
  ChevronDown,
  CircleHelp,
  LayoutDashboard,
  ListTodo,
  LogOut,
  Menu,
  Network,
  Shield,
  Workflow,
  X,
} from "lucide-react";

import type { UserProfile } from "@/api/types";

export type PageKey =
  | "overview"
  | "agents"
  | "tasks"
  | "executions"
  | "trust";

const navigation = [
  { key: "overview", label: "Overview", icon: LayoutDashboard },
  { key: "agents", label: "Agents", icon: Bot },
  { key: "tasks", label: "Tasks", icon: ListTodo },
  { key: "executions", label: "Executions", icon: Workflow },
  { key: "trust", label: "Trust & security", icon: Shield },
] as const;

const pageDetails: Record<PageKey, { title: string; caption: string }> = {
  overview: { title: "Overview", caption: "Your agent network at a glance" },
  agents: { title: "Agents", caption: "Manage your registered agents" },
  tasks: { title: "Tasks", caption: "Organize work and assignments" },
  executions: { title: "Executions", caption: "Monitor multi-agent workflows" },
  trust: { title: "Trust & security", caption: "Reputation, identity, and events" },
};

export function AppShell({
  activePage,
  onNavigate,
  user,
  onLogout,
  children,
}: {
  activePage: PageKey;
  onNavigate: (page: PageKey) => void;
  user: UserProfile;
  onLogout: () => void;
  children: ReactNode;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const details = pageDetails[activePage];
  const initials = user.username
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  function navigate(page: PageKey) {
    onNavigate(page);
    setMobileOpen(false);
  }

  return (
    <div className="app-shell">
      {mobileOpen && (
        <button
          aria-label="Close navigation"
          className="mobile-scrim"
          onClick={() => setMobileOpen(false)}
          type="button"
        />
      )}
      <aside className={`sidebar ${mobileOpen ? "sidebar--open" : ""}`}>
        <div className="sidebar__brand">
          <span className="brand-mark">
            <Network size={18} strokeWidth={2.2} />
          </span>
          <span className="brand-name">AgentMesh</span>
          <button
            aria-label="Close navigation"
            className="icon-button sidebar__close"
            onClick={() => setMobileOpen(false)}
            type="button"
          >
            <X size={18} />
          </button>
        </div>

        <div className="workspace-switcher">
          <div className="workspace-switcher__mark">A</div>
          <div>
            <strong>My workspace</strong>
            <span>Agent network</span>
          </div>
          <ChevronDown size={15} />
        </div>

        <p className="nav-label">Workspace</p>
        <nav aria-label="Main navigation" className="main-nav">
          {navigation.map(({ key, label, icon: Icon }) => (
            <button
              aria-current={activePage === key ? "page" : undefined}
              className={`nav-item ${activePage === key ? "nav-item--active" : ""}`}
              key={key}
              onClick={() => navigate(key)}
              type="button"
            >
              <Icon size={18} strokeWidth={1.8} />
              <span>{label}</span>
              {key === "executions" && (
                <span className="nav-item__hint" aria-hidden="true">
                  <Activity size={13} />
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar__spacer" />
        <div className="sidebar-status">
          <span className="sidebar-status__icon">
            <CircleHelp size={17} />
          </span>
          <div>
            <strong>Need a hand?</strong>
            <span>Check your API connection</span>
          </div>
        </div>
        <div className="sidebar__profile">
          <span className="user-avatar">{initials || "U"}</span>
          <div className="sidebar__profile-copy">
            <strong>{user.username}</strong>
            <span>{user.email}</span>
          </div>
          <button
            aria-label="Sign out"
            className="icon-button"
            onClick={onLogout}
            title="Sign out"
            type="button"
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <div className="main-frame">
        <header className="topbar">
          <button
            aria-label="Open navigation"
            className="icon-button topbar__menu"
            onClick={() => setMobileOpen(true)}
            type="button"
          >
            <Menu size={19} />
          </button>
          <div className="topbar__titles">
            <span>AgentMesh / Workspace</span>
            <strong>{details.title}</strong>
          </div>
          <div className="topbar__right">
            <span className="system-chip">
              <span className="system-chip__dot" />
              Operations console
            </span>
            <button className="topbar-user" onClick={onLogout} type="button">
              <span className="user-avatar user-avatar--small">{initials || "U"}</span>
              <span>{user.username}</span>
              <LogOut size={15} />
            </button>
          </div>
        </header>
        <main className="workspace-content">
          <div className="workspace-content__heading">
            <p>{details.caption}</p>
          </div>
          {children}
        </main>
      </div>
    </div>
  );
}
