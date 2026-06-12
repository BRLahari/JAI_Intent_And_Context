import type { Role } from "../../../types";

export type CountableGroup = {
  owner_count?: number;
  admin_count?: number;
  member_count?: number;
  workflow_count?: number;
};

export const formatDate = (value?: string | null) => {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
};

export const formatDateTime = (value?: string | null) => {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
};

export const getRoleName = (role?: Role | string | null) => {
  if (!role) return "—";
  return typeof role === "string" ? role : role.name;
};

export const getCount = (value?: number) => value ?? 0;

export const normalizeRoleName = (role?: Role | string | null) =>
  getRoleName(role).toUpperCase();

export const isRole = (
  role: Role | string | null | undefined,
  expected: string,
) => normalizeRoleName(role) === expected.toUpperCase();
