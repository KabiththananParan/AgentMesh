import { useState, type FormEvent } from "react";
import { ArrowRight, LoaderCircle, Network, ShieldCheck } from "lucide-react";

import { readableError } from "@/api/client";
import { useAuth } from "@/auth/AuthProvider";

export function LoginPage() {
  const { login, register, error: sessionError } = useAuth();
  const [isRegistering, setIsRegistering] = useState(false);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setFormError(null);
    try {
      if (isRegistering) {
        await register(username.trim(), email.trim(), password);
      } else {
        await login(email.trim(), password);
      }
    } catch (error) {
      setFormError(readableError(error));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-story" aria-label="AgentMesh introduction">
        <div className="brand-lockup brand-lockup--large">
          <span className="brand-mark">
            <Network size={20} strokeWidth={2.2} />
          </span>
          <span>AgentMesh</span>
        </div>
        <div className="login-story__copy">
          <span className="eyebrow eyebrow--light">Multi-agent operations</span>
          <h1>Put your agents to work. Keep humans in control.</h1>
          <p>
            Coordinate trusted agents, follow every execution, and make
            confident decisions from one workspace.
          </p>
        </div>
        <div className="login-proof">
          <ShieldCheck size={17} />
          <span>Ownership-aware access · Auditable execution</span>
        </div>
        <div className="login-decoration" aria-hidden="true">
          <span />
          <span />
          <span />
          <span />
          <span />
          <span />
        </div>
      </section>

      <section className="login-panel">
        <div className="login-panel__inner">
          <p className="eyebrow">{isRegistering ? "Get started" : "Welcome back"}</p>
          <h2>{isRegistering ? "Create your workspace" : "Sign in to AgentMesh"}</h2>
          <p className="muted-copy">
            {isRegistering
              ? "Create an account to register and manage your agents."
              : "Use your AgentMesh account to continue."}
          </p>

          {(formError || sessionError) && (
            <div className="notice notice--error" role="alert">
              {formError ?? sessionError}
            </div>
          )}

          <form className="form-stack" onSubmit={handleSubmit}>
            {isRegistering && (
              <label className="field">
                <span>Name</span>
                <input
                  autoComplete="username"
                  maxLength={50}
                  minLength={3}
                  onChange={(event) => setUsername(event.target.value)}
                  placeholder="Your name"
                  required
                  value={username}
                />
              </label>
            )}
            <label className="field">
              <span>Email address</span>
              <input
                autoComplete="email"
                onChange={(event) => setEmail(event.target.value)}
                placeholder="name@company.com"
                required
                type="email"
                value={email}
              />
            </label>
            <label className="field">
              <span>Password</span>
              <input
                autoComplete={isRegistering ? "new-password" : "current-password"}
                maxLength={128}
                minLength={isRegistering ? 8 : undefined}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="At least 8 characters"
                required
                type="password"
                value={password}
              />
            </label>
            <button className="button button--primary button--wide" disabled={submitting}>
              {submitting ? (
                <>
                  <LoaderCircle className="spin" size={17} />
                  {isRegistering ? "Creating account…" : "Signing in…"}
                </>
              ) : (
                <>
                  {isRegistering ? "Create account" : "Sign in"}
                  <ArrowRight size={17} />
                </>
              )}
            </button>
          </form>

          <p className="login-switch">
            {isRegistering ? "Already have an account?" : "New to AgentMesh?"}
            <button
              className="text-button"
              onClick={() => {
                setIsRegistering((value) => !value);
                setFormError(null);
              }}
              type="button"
            >
              {isRegistering ? "Sign in" : "Create account"}
            </button>
          </p>
          <p className="login-footnote">
            Access is scoped by the permissions enforced by the AgentMesh API.
          </p>
        </div>
      </section>
    </main>
  );
}
