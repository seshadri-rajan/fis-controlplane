import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { ApiError } from "../../lib/api/client";
import { HOME_PATH } from "../navigation/paths";
import { useAuth } from "./AuthProvider";

const field = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const label = "block text-xs font-medium text-slate-600 mb-1";

export default function LoginPage() {
  const { signIn, signInWithMicrosoft, error: sessionError } = useAuth();
  const navigate = useNavigate();
  const [userName, setUserName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function microsoftSignIn() {
    setBusy(true);
    setError(null);
    try {
      await signInWithMicrosoft();
      navigate(HOME_PATH, { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Microsoft sign-in failed.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(userName);
      // Signing in always starts from Home, even when the form was shown on a deep link.
      navigate(HOME_PATH, { replace: true });
    } catch (cause) {
      setError(
        cause instanceof ApiError && (cause.status === 403 || cause.status === 503)
          ? cause.message
          : "Invalid credentials.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-sm">
      <form onSubmit={submit} className="space-y-4 rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-lg font-semibold">Sign in</h1>
        <button
          type="button"
          disabled={busy}
          onClick={() => void microsoftSignIn()}
          className="w-full rounded-md bg-indigo-700 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          Sign in with Microsoft
        </button>
        {import.meta.env.DEV && (
          <p className="text-xs text-amber-700">Or use a development demo username below. The password is ignored; demo login does not authenticate API requests.</p>
        )}

        {import.meta.env.DEV && (
          <div>
            <label className={label} htmlFor="user">
              User name
            </label>
            <input
              id="user"
              className={field}
              autoComplete="username"
              value={userName}
              onChange={(e) => setUserName(e.target.value)}
              required
            />
          </div>
        )}

        {import.meta.env.DEV && (
          <div>
            <label className={label} htmlFor="password">
              Password (ignored in development)
            </label>
            <input
              id="password"
              type="password"
              className={field}
              autoComplete="off"
            />
          </div>
        )}

        {(error || sessionError) && (
          <p role="alert" className="rounded-md bg-rose-50 p-2 text-sm text-rose-800">
            {error || sessionError}
          </p>
        )}

        {import.meta.env.DEV && (
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? "Signing in…" : "Demo sign in"}
          </button>
        )}
      </form>
    </div>
  );
}
