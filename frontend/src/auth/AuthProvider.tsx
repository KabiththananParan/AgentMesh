import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  AUTH_EXPIRED_EVENT,
  ApiError,
  api,
  clearSessionToken,
  getSessionToken,
  isTokenExpired,
  readableError,
  setSessionToken,
} from "@/api/client";
import type { UserProfile } from "@/api/types";

interface AuthContextValue {
  user: UserProfile | null;
  ready: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (
    username: string,
    email: string,
    password: string,
  ) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [ready, setReady] = useState(() => {
    const token = getSessionToken();
    return !token || isTokenExpired(token);
  });
  const [error, setError] = useState<string | null>(null);

  const logout = useCallback(() => {
    clearSessionToken();
    setUser(null);
    setError(null);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    setError(null);
    const tokenResponse = await api.login(email, password);
    setSessionToken(tokenResponse.access_token);
    try {
      const profile = await api.getMyProfile();
      setUser(profile);
    } catch (requestError) {
      clearSessionToken();
      setUser(null);
      throw requestError;
    }
  }, []);

  const register = useCallback(
    async (username: string, email: string, password: string) => {
      await api.registerUser({ username, email, password });
      await login(email, password);
    },
    [login],
  );

  useEffect(() => {
    let active = true;
    const token = getSessionToken();
    if (!token || isTokenExpired(token)) {
      clearSessionToken();
      return;
    }

    void api
      .getMyProfile()
      .then((profile) => {
        if (active) setUser(profile);
      })
      .catch((requestError: unknown) => {
        if (
          active &&
          (!(requestError instanceof ApiError) || requestError.status !== 401)
        ) {
          setError(readableError(requestError));
        }
      })
      .finally(() => {
        if (active) setReady(true);
      });

    const handleUnauthorized = () => {
      setUser(null);
      setError("Your session expired. Sign in again to continue.");
    };
    window.addEventListener(AUTH_EXPIRED_EVENT, handleUnauthorized);
    return () => {
      active = false;
      window.removeEventListener(AUTH_EXPIRED_EVENT, handleUnauthorized);
    };
  }, []);

  const value = useMemo(
    () => ({ user, ready, error, login, register, logout }),
    [user, ready, error, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider.");
  }
  return context;
}
