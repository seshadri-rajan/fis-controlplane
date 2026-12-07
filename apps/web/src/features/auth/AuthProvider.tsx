import { createContext, useContext, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  restoreSession, login as loginRequest, logout as logoutRequest, loginWithEntra,
} from "../../lib/api/client";
import type { AuthUser } from "../../lib/api/client";
import { authEnabled } from "./authConfig";

type AuthValue = {
  user: AuthUser | null;
  isLoading: boolean;
  error: string | null;
  signInWithMicrosoft: () => Promise<void>;
  signIn: (userName: string) => Promise<void>;
  signOut: () => Promise<void>;
  has: (role: string) => boolean;
};

const AuthContext = createContext<AuthValue | null>(null);

const AUTH_DISABLED_USER: AuthUser = {
  id: "auth-disabled",
  user_name: "authentication-disabled",
  roles: ["ADMIN"],
};

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { data, error, isLoading: isSessionLoading } = useQuery({
    queryKey: ["me"],
    queryFn: restoreSession,
    enabled: authEnabled,
    retry: false,
  });

  const signIn = useMutation({
    mutationFn: (userName: string) => loginRequest(userName),
    onSuccess: (user) => {
      queryClient.clear();
      queryClient.setQueryData(["me"], user);
    },
  });

  const microsoftSignIn = useMutation({
    mutationFn: loginWithEntra,
    onSuccess: (user) => {
      queryClient.clear();
      queryClient.setQueryData(["me"], user);
    },
  });

  const signOut = useMutation({
    mutationFn: logoutRequest,
    onSuccess: () => {
      queryClient.clear();
      queryClient.setQueryData(["me"], null);
    },
  });

  const user = authEnabled ? (data ?? null) : AUTH_DISABLED_USER;

  const value: AuthValue = {
    user,
    isLoading: authEnabled ? isSessionLoading : false,
    error: error instanceof Error ? error.message : null,
    signInWithMicrosoft: async () => { await microsoftSignIn.mutateAsync(); },
    signIn: async (userName) => {
      await signIn.mutateAsync(userName);
    },
    signOut: async () => {
      if (authEnabled) await signOut.mutateAsync();
    },
    // ADMIN is a superset of the other roles, matching the server-side guard.
    has: (role) => !!user && (user.roles.includes(role) || user.roles.includes("ADMIN")),
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
