# Authentication

The build-time setting `VITE_AUTH_ENABLED` controls UI authentication and defaults to `false`
in every environment. With `false`, the UI skips login, displays an authentication-disabled
warning, and uses an ADMIN identity. With `true` in development, a frontend-only demo login
supports `admin`, `editor1`, `viewer1`, `approver1`, and `uploader1`, with the public test
password `password123`; `disabled1` is disabled. This demo login makes no API call and produces
no bearer token, so it only works with backend authentication disabled. It is not security.
Only `true` and `false` are valid; restart the dev server or rebuild after changing the setting.

This switch does not control backend authentication. Disabling backend authentication permits
unauthenticated requests and must not be used for production. Production sign-in remains
unavailable until Entra/OIDC sign-in and token lifecycle are implemented; demo sessions cannot
be restored in production. Do not rely on UI role checks as authorization.
