import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  api,
  AUTH_EXPIRED_EVENT,
  clearSessionToken,
  getSessionToken,
  SESSION_TOKEN_KEY,
  setSessionToken,
} from "@/api/client";

describe("API authentication", () => {
  beforeEach(() => {
    clearSessionToken();
    vi.stubGlobal("fetch", vi.fn());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    clearSessionToken();
  });

  it("submits login credentials as OAuth2 form data without a bearer token", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ access_token: "test-token", token_type: "bearer" }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(api.login("owner@example.com", "secret")).resolves.toEqual({
      access_token: "test-token",
      token_type: "bearer",
    });

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toContain("/auth/login");
    expect(options?.method).toBe("POST");
    expect(new Headers(options?.headers).get("Content-Type")).toBe(
      "application/x-www-form-urlencoded",
    );
    expect(new Headers(options?.headers).has("Authorization")).toBe(false);
    expect(options?.body?.toString()).toContain("username=owner%40example.com");
    expect(options?.body?.toString()).toContain("password=secret");
  });

  it("clears an expired session and emits the unauthorized event on 401", async () => {
    setSessionToken("expired-token");
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not authenticated" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const onExpired = vi.fn();
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);

    await expect(api.getMyProfile()).rejects.toMatchObject({
      status: 401,
      message: "Not authenticated",
    });

    expect(getSessionToken()).toBeNull();
    expect(window.sessionStorage.getItem(SESSION_TOKEN_KEY)).toBeNull();
    expect(onExpired).toHaveBeenCalledOnce();
    window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
  });
});
