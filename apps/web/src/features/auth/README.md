# Authentication

The build-time setting `VITE_AUTH_ENABLED` controls UI authentication and defaults to `false`
in every environment. With `false`, the UI skips login, displays an authentication-disabled
warning, and uses an ADMIN identity. With `true` in development, a frontend-only demo login
supports `admin`, `editor1`, `viewer1`, `approver1`, and `uploader1`.
The password field is optional and ignored; `disabled1` is disabled. This demo login makes no API call and produces
no bearer token, so it only works with backend authentication disabled. It is not security.
Only `true` and `false` are valid; restart the dev server or rebuild after changing the setting.

This switch does not control backend authentication. Disabling backend authentication permits
unauthenticated requests and must not be used for production. Demo sessions cannot be restored
in production. Do not rely on UI role checks as authorization.

## Microsoft Entra

The Microsoft button uses MSAL Browser's Authorization Code flow with PKCE in a popup.
No username/password is sent to our backend, and no client secret belongs in the SPA.
Copy the placeholders from [the environment example](../../../.env.example) into `apps/web/.env`:

```dotenv
VITE_AUTH_ENABLED=true
VITE_ENTRA_TENANT_ID=<tenant-guid>
VITE_ENTRA_CLIENT_ID=<spa-client-guid>
VITE_ENTRA_REDIRECT_URI=http://localhost:5173/redirect.html
VITE_ENTRA_CALENDAR_SCOPES=api://<calendar-api-client-guid>/access_as_user
VITE_ENTRA_CONTROL_PLANE_SCOPES=api://<control-plane-api-client-guid>/access_as_user
```

1. Register a single-tenant SPA in Entra. Add the exact redirect URI
   `http://localhost:5173/redirect.html` for development (or the actual host and port, such as
   `http://127.0.0.1:5190/redirect.html`, if permitted by Entra), and
   `https://<production-host>/redirect.html` for production. Set `VITE_ENTRA_REDIRECT_URI`
   to that exact same-origin URL. A different callback path is supported if the server serves
   the built redirect bridge at that path. Both sign-in and popup sign-out use this configured
   callback; after completion, the main application goes to Home. Do not enable implicit grant.
2. Expose a delegated scope on each backend API registration, grant the SPA permissions to
   those scopes, and grant tenant admin consent when required. For one shared API audience,
   configure both scope settings identically; for separate audiences, configure each separately.
   Do not use Microsoft Graph scopes for these APIs.
3. Configure each backend's issuer, audience, JWKS endpoint, role mapping and access policies.
   Enable `CALENDAR_AUTH_ENABLED` and `CONTROL_PLANE_AUTH_ENABLED` for deployment.
   Delegated scope consent does not replace the app roles required by those policies.
4. Assign app roles on the SPA registration for UI controls and on the API registrations for
   backend authorization. `VITE_ENTRA_ROLE_MAP` maps the SPA ID token's `roles` claim to
   `VIEWER`, `EDITOR`, and `ADMIN` (identity mapping by default). Keep these assignments
   consistent with backend roles. ID tokens are never sent as API bearer tokens.

MSAL stores its cache in session storage, restores its selected account after reload, and
silently acquires/refreshes the correct access token for Calendar versus Control Plane URLs.
Tokens are attached only to recognized relative `/v1` API routes. If consent, MFA or a new login
is needed, requests fail explicitly: sign out and sign in again. Popup cancellation and sign-out
errors are displayed. Signing out clears cached application data and signs out through Entra.

Serve `redirect.html` as a real static page, outside SPA route/auth guards, with no COOP header.
It is the MSAL v5 redirect bridge, included as a separate Vite build entry. Allow Microsoft
identity endpoints in deployment CSP rules and popups in the browser. Serve the app over HTTPS
(except permitted loopback development URLs). Restart Vite/rebuild after configuration changes.
Live tenant login cannot be tested until the placeholder settings and app registrations exist.
