export type Role = "DEMANDEUR" | "ADMINISTRATEUR";

export type AuthProvider = "LOCAL" | "LDAP";

export type AuthUser = {
  id: string;
  username: string;
  full_name: string;
  email: string;
  role: Role;
  auth_provider: AuthProvider;
};

export type LoginResponse = {
  user: AuthUser;
  csrf_token: string;
};

export const roleLabels: Record<Role, string> = {
  DEMANDEUR: "Demandeur",
  ADMINISTRATEUR: "Administrateur",
};

export const providerLabels: Record<AuthProvider, string> = {
  LOCAL: "Compte local",
  LDAP: "Active Directory",
};

export function homePathForRole(role: Role): string {
  return role === "ADMINISTRATEUR" ? "/admin" : "/demandeur";
}
