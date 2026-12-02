export function parseAuthEnabled(value: string | undefined): boolean {
  if (value === undefined || value === "false") return false;
  if (value === "true") return true;
  throw new Error("VITE_AUTH_ENABLED must be either true or false.");
}

export const authEnabled = parseAuthEnabled(import.meta.env.VITE_AUTH_ENABLED);
