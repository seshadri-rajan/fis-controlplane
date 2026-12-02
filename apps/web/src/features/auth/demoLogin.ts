import type { AuthUser } from "../../lib/api/client";

const roles: Record<string, string> = {
  admin: "ADMIN",
  editor1: "EDITOR",
  viewer1: "VIEWER",
  approver1: "APPROVER",
  uploader1: "UPLOADER",
};

export function demoLogin(userName: string, password: string): AuthUser | "disabled" | null {
  if (userName === "disabled1" && password === "password123") {
    return "disabled";
  }
  const role = Object.hasOwn(roles, userName) ? roles[userName] : undefined;
  if (!role || password !== "password123") return null;
  return { id: userName, user_name: userName, roles: [role] };
}
