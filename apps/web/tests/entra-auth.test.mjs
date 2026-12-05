import assert from "node:assert/strict";
import { after, before, beforeEach, test } from "node:test";
import { createServer } from "vite";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

let server;
let entra;
let api;
let LoginPage;
let AuthProvider;
let MemoryRouter;
let activeAccount;
let popupError;
let tokenError;
let logoutError;
let stored;
const calls = [];
const account = {
  homeAccountId: "account-1",
  username: "test@example.invalid",
  name: "Test User",
  idTokenClaims: { roles: ["Calendar.Read", "Calendar.Admin", "unknown"] },
};

class InteractionRequiredAuthError extends Error {}

before(async () => {
  Object.assign(process.env, {
    VITE_AUTH_ENABLED: "true",
    VITE_ENTRA_TENANT_ID: "11111111-1111-1111-1111-111111111111",
    VITE_ENTRA_CLIENT_ID: "22222222-2222-2222-2222-222222222222",
    VITE_ENTRA_REDIRECT_URI: "http://localhost:5173/custom-callback",
    VITE_ENTRA_CALENDAR_SCOPES: "api://calendar/access_as_user",
    VITE_ENTRA_CONTROL_PLANE_SCOPES: "api://metadata/access_as_user",
    VITE_ENTRA_ROLE_MAP: '{"Calendar.Read":"VIEWER","Calendar.Admin":"ADMIN"}',
  });
  globalThis.window = { location: { origin: "http://localhost:5173" } };
  globalThis.sessionStorage = {
    getItem: () => stored ?? null,
    setItem: (_key, value) => { stored = value; },
    removeItem: () => { stored = undefined; },
  };
  globalThis.__entraTest = {
    InteractionRequiredAuthError,
    PublicClientApplication: class {
      constructor(config) { calls.push(["config", config]); }
      async initialize() {}
      getActiveAccount() { return activeAccount; }
      setActiveAccount(value) { activeAccount = value; }
      async loginPopup(request) {
        calls.push(["login", request]);
        if (popupError) throw popupError;
        return { account, accessToken: "login-token" };
      }
      async acquireTokenSilent(request) {
        calls.push(["silent", request]);
        if (tokenError) throw tokenError;
        return { accessToken: `token:${request.scopes[0]}` };
      }
      async logoutPopup(request) {
        calls.push(["logout", request]);
        if (logoutError) throw logoutError;
        activeAccount = null;
      }
    },
  };
  server = await createServer({
    plugins: [{
      name: "test-msal",
      enforce: "pre",
      resolveId(id) {
        if (id === "@azure/msal-browser") return "\0test-msal";
      },
      load(id) {
        if (id === "\0test-msal") return `
          export const PublicClientApplication = globalThis.__entraTest.PublicClientApplication;
          export const InteractionRequiredAuthError = globalThis.__entraTest.InteractionRequiredAuthError;
        `;
      },
    }],
    server: { middlewareMode: true, hmr: false },
    ssr: { noExternal: ["@azure/msal-browser", "react-router"] },
    optimizeDeps: { noDiscovery: true },
    appType: "custom",
  });
  entra = await server.ssrLoadModule("/src/features/auth/entra.ts");
  api = await server.ssrLoadModule("/src/lib/api/client.ts");
  LoginPage = (await server.ssrLoadModule("/src/features/auth/LoginPage.tsx")).default;
  AuthProvider = (await server.ssrLoadModule("/src/features/auth/AuthProvider.tsx")).AuthProvider;
  MemoryRouter = (await server.ssrLoadModule("react-router")).MemoryRouter;
});

beforeEach(() => {
  activeAccount = null;
  popupError = tokenError = logoutError = undefined;
  stored = undefined;
  calls.length = 0;
  globalThis.fetch = async (path, options) => {
    calls.push(["fetch", path, options]);
    return Response.json({ ok: true });
  };
});

after(async () => {
  await server?.close();
  delete globalThis.__entraTest;
});

test("Microsoft login maps only assigned roles and restores the selected account", async () => {
  assert.equal(await entra.restoreEntraSession(), null);
  const user = await api.loginWithEntra();
  assert.deepEqual(user, { id: "account-1", user_name: "Test User", roles: ["VIEWER", "ADMIN"] });
  assert.deepEqual(await api.restoreSession(), user);
  const config = calls.find(([name]) => name === "config")[1];
  assert.equal(config.auth.authority, "https://login.microsoftonline.com/11111111-1111-1111-1111-111111111111");
  assert.equal(config.auth.redirectUri, "http://localhost:5173/custom-callback");
  assert.equal(config.auth.postLogoutRedirectUri, "http://localhost:5173/custom-callback");
  assert.deepEqual(calls.find(([name]) => name === "login")[1], {
    scopes: ["api://calendar/access_as_user"],
    extraScopesToConsent: ["api://metadata/access_as_user"],
    prompt: "select_account",
  });
  assert.equal(stored, undefined);
});

test("Calendar and metadata requests obtain separate API tokens, never the ID/login token", async () => {
  activeAccount = account;
  for (const [path, resource] of [
    ["/v1/calendars?limit=100", "calendar"],
    ["/v1/calendars/MyCalendar/upload", "calendar"],
    ["/v1/dags?page=1", "metadata"],
    ["/v1/FFIO/dags/parent/tasks/child", "metadata"],
  ]) {
    await api.request(path);
    const request = calls.filter(([name]) => name === "fetch").at(-1);
    assert.equal(request[2].headers.Authorization, `Bearer token:api://${resource}/access_as_user`);
  }
});

test("unrecognized URLs never receive tokens or reach fetch", async () => {
  activeAccount = account;
  for (const path of [
    "https://example.invalid/v1/calendars", "//example.invalid/v1/calendars",
    "/health", "/v1/calendars-other",
  ]) {
    await assert.rejects(api.request(path), /unrecognized API URL/);
  }
  assert.equal(calls.length, 0);
});

test("missing accounts and interaction-required renewal failures prevent API requests", async () => {
  await assert.rejects(api.request("/v1/calendars"), /Sign in with Microsoft/);
  activeAccount = account;
  tokenError = new InteractionRequiredAuthError();
  await assert.rejects(api.request("/v1/dags"), /Sign out and sign in again/);
  tokenError = new Error("Token endpoint unavailable");
  await assert.rejects(api.request("/v1/dags"), /Token endpoint unavailable/);
  assert.ok(calls.every(([name]) => name !== "fetch"));
});

test("popup cancellation and logout errors propagate instead of reporting success", async () => {
  popupError = new Error("Popup cancelled");
  await assert.rejects(api.loginWithEntra(), /Popup cancelled/);
  assert.equal(activeAccount, null);
  activeAccount = account;
  logoutError = new Error("Logout blocked");
  await assert.rejects(api.logout(), /Logout blocked/);
  assert.equal(activeAccount, account);
  logoutError = undefined;
  await api.logout();
  assert.equal(await api.restoreSession(), null);
});

test("development demo login stays local and does not send an old token", async () => {
  await api.login("admin");
  await api.request("/v1/calendars");
  assert.ok(calls.every(([name]) => name !== "silent" && name !== "login"));
  const request = calls.find(([name]) => name === "fetch");
  assert.equal(request[2].headers.Authorization, undefined);
  assert.equal((await api.restoreSession()).user_name, "admin");
  assert.equal((await api.login("viewer1")).roles[0], "VIEWER");
  await api.logout();
  assert.equal(stored, undefined);
});

test("development sign-in shows an optional ignored password and retains Microsoft sign-in", () => {
  const html = renderToStaticMarkup(React.createElement(
    QueryClientProvider,
    { client: new QueryClient() },
    React.createElement(MemoryRouter, null,
      React.createElement(AuthProvider, null, React.createElement(LoginPage))),
  ));
  assert.match(html, /id="user"/);
  assert.match(html, /id="password"[^>]*type="password"/);
  assert.match(html, /Password \(ignored in development\)/);
  assert.match(html, /Demo sign in/);
  assert.match(html, /Sign in with Microsoft/);
});
