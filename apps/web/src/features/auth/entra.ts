import {
  InteractionRequiredAuthError,
  PublicClientApplication,
  type AccountInfo,
} from "@azure/msal-browser";

import type { AuthUser } from "../../lib/api/client";
import { HOME_PATH } from "../navigation/paths";

const tenantId = import.meta.env.VITE_ENTRA_TENANT_ID?.trim() ?? "";
const clientId = import.meta.env.VITE_ENTRA_CLIENT_ID?.trim() ?? "";
export const entraConfigured = !!tenantId && !!clientId;

function scopes(value: string | undefined, name: string): string[] {
  const result = value?.trim().split(/\s+/).filter(Boolean) ?? [];
  if (!result.length) throw new Error(`Configure ${name} before using Microsoft sign-in.`);
  const resources = new Set(result.map((scope) => scope.slice(0, scope.lastIndexOf("/"))));
  if (resources.size !== 1 || resources.has("")) {
    throw new Error(`${name} must contain scopes for exactly one API resource.`);
  }
  return result;
}

function apiScopes(api: "calendar" | "metadata"): string[] {
  return api === "calendar"
    ? scopes(import.meta.env.VITE_ENTRA_CALENDAR_SCOPES, "VITE_ENTRA_CALENDAR_SCOPES")
    : scopes(import.meta.env.VITE_ENTRA_CONTROL_PLANE_SCOPES, "VITE_ENTRA_CONTROL_PLANE_SCOPES");
}

function roleMap(): Record<string, string> {
  const value: unknown = JSON.parse(
    import.meta.env.VITE_ENTRA_ROLE_MAP ?? '{"VIEWER":"VIEWER","EDITOR":"EDITOR","ADMIN":"ADMIN"}',
  );
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      Object.values(value).some((role) => !["VIEWER", "EDITOR", "ADMIN"].includes(String(role)))) {
    throw new Error("VITE_ENTRA_ROLE_MAP must map Entra app roles to VIEWER, EDITOR, or ADMIN.");
  }
  return Object.fromEntries(Object.entries(value).map(([key, role]) => [key, String(role)]));
}

let application: Promise<PublicClientApplication> | undefined;

function redirectUri(): string {
  const configured = import.meta.env.VITE_ENTRA_REDIRECT_URI?.trim();
  if (!configured) throw new Error("Configure VITE_ENTRA_REDIRECT_URI for Microsoft sign-in.");
  const uri = new URL(configured);
  if (uri.origin !== window.location.origin || uri.search || uri.hash) {
    throw new Error("VITE_ENTRA_REDIRECT_URI must be a same-origin callback URL without query or fragment.");
  }
  return uri.href;
}

async function getApplication(): Promise<PublicClientApplication> {
  if (!entraConfigured) {
    throw new Error("Configure VITE_ENTRA_TENANT_ID and VITE_ENTRA_CLIENT_ID for Microsoft sign-in.");
  }
  const guid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  if (!guid.test(tenantId) || !guid.test(clientId)) {
    throw new Error("Entra tenant and client IDs must be valid GUIDs, not placeholders.");
  }
  apiScopes("calendar");
  apiScopes("metadata");
  roleMap();
  const callback = redirectUri();
  application ??= (async () => {
    const app = new PublicClientApplication({
      auth: {
        clientId,
        authority: `https://login.microsoftonline.com/${tenantId}`,
        redirectUri: callback,
        postLogoutRedirectUri: callback,
      },
      cache: { cacheLocation: "sessionStorage" },
    });
    await app.initialize();
    return app;
  })();
  return application;
}

function toUser(account: AccountInfo): AuthUser {
  const mapping = roleMap();
  const roles = account.idTokenClaims?.roles ?? [];
  return {
    id: account.homeAccountId,
    user_name: account.name || account.username,
    roles: [...new Set(roles.filter((role) => Object.hasOwn(mapping, role)).map((role) => mapping[role]))],
  };
}

export async function restoreEntraSession(): Promise<AuthUser | null> {
  if (!tenantId && !clientId) return null;
  const app = await getApplication();
  const account = app.getActiveAccount();
  return account ? toUser(account) : null;
}

export async function signInEntra(): Promise<AuthUser> {
  const app = await getApplication();
  const result = await app.loginPopup({
    scopes: apiScopes("calendar"),
    extraScopesToConsent: apiScopes("metadata"),
    prompt: "select_account",
  });
  if (!result.account) throw new Error("Microsoft sign-in did not return an account.");
  app.setActiveAccount(result.account);
  return toUser(result.account);
}

export async function signOutEntra(): Promise<void> {
  const app = await getApplication();
  const account = app.getActiveAccount();
  if (account) await app.logoutPopup({
    account,
    mainWindowRedirectUri: new URL(HOME_PATH, window.location.origin).href,
  });
}

export async function entraAccessToken(path: string): Promise<string> {
  let api: "calendar" | "metadata";
  if (/^\/v1\/calendars(?:\/|\?|$)/.test(path)) api = "calendar";
  else if (/^\/v1\/(?:dags(?:\?|$)|[^/?#]+\/dags\/)/.test(path)) api = "metadata";
  else throw new Error("Refusing to attach an Entra token to an unrecognized API URL.");
  const app = await getApplication();
  const account = app.getActiveAccount();
  if (!account) throw new Error("Sign in with Microsoft before calling the API.");
  try {
    const result = await app.acquireTokenSilent({ account, scopes: apiScopes(api) });
    if (!result.accessToken) throw new Error("Microsoft did not return an API access token.");
    return result.accessToken;
  } catch (error) {
    if (error instanceof InteractionRequiredAuthError) {
      throw new Error("Microsoft sign-in requires attention. Sign out and sign in again to continue.");
    }
    throw error;
  }
}
