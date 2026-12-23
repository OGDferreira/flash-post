import { apiRequest } from "@/services/api";

// ---- Types ----

export type XAccountStatus = "connected" | "disconnected" | "error";

export interface XAccount {
  id: string;
  x_user_id: string;
  username: string;
  display_name: string | null;
  profile_image_url: string | null;
  status: XAccountStatus;
  token_expires_at: string | null;
  publication_count: number;
  folder_id: string | null;
  connected_at: string;
}

export interface XFolder {
  id: string;
  name: string;
  accounts: XAccount[];
}

export interface XLoop {
  id: string;
  name: string;
  status: "active" | "paused" | "archived";
  interval_minutes: number;
  daily_limit: number;
  content_items: XLoopContent[];
  account_ids: string[];
  next_run_at: string | null;
  created_at: string;
}

export interface XLoopContent {
  id: string;
  text: string;
  media_ids: string[];
  position: number;
}

export interface XScheduledPost {
  id: string;
  text: string;
  scheduled_at: string;
  status: "pending" | "publishing" | "done" | "failed" | "cancelled";
  account_ids: string[];
  thread_items: { text: string }[];
  created_at: string;
}

export interface XPublication {
  id: string;
  account_id: string;
  username: string;
  tweet_id: string | null;
  text: string;
  status: "confirmed" | "failed";
  published_at: string;
  error_message: string | null;
}

export interface XApiUsage {
  endpoint: string;
  calls_today: number;
  calls_month: number;
  last_call_at: string | null;
}

// ---- Accounts ----

export const xAccountsQueryKey = ["x-accounts"] as const;

export const fetchXAccounts = () =>
  apiRequest<{ accounts: XAccount[] }>("/api/x/accounts");

export const connectXAccount = (returnTo: string) =>
  apiRequest<{ authorization_url: string }>(
    `/api/x/connect?${new URLSearchParams({ return_to: returnTo })}`,
    { method: "POST" },
  );

export const disconnectXAccount = (accountId: string) =>
  apiRequest<{ message: string }>(`/api/x/accounts/${accountId}`, {
    method: "DELETE",
  });

export const reconnectXAccount = (accountId: string, returnTo: string) =>
  apiRequest<{ authorization_url: string }>(
    `/api/x/accounts/${accountId}/reconnect?${new URLSearchParams({ return_to: returnTo })}`,
    { method: "POST" },
  );

// ---- Folders ----

export const xFoldersQueryKey = ["x-folders"] as const;

export const fetchXFolders = () =>
  apiRequest<{ folders: XFolder[] }>("/api/x/folders");

export const createXFolder = (name: string) =>
  apiRequest<XFolder>("/api/x/folders", { method: "POST", body: { name } });

export const updateXFolder = (id: string, name: string) =>
  apiRequest<XFolder>(`/api/x/folders/${id}`, { method: "PUT", body: { name } });

export const deleteXFolder = (id: string) =>
  apiRequest<{ message: string }>(`/api/x/folders/${id}`, { method: "DELETE" });

export const addAccountToFolder = (folderId: string, accountId: string) =>
  apiRequest<{ message: string }>(`/api/x/folders/${folderId}/accounts`, {
    method: "POST",
    body: { account_id: accountId },
  });

export const removeAccountFromFolder = (folderId: string, accountId: string) =>
  apiRequest<{ message: string }>(
    `/api/x/folders/${folderId}/accounts/${accountId}`,
    { method: "DELETE" },
  );

// ---- Loops ----

export const xLoopsQueryKey = ["x-loops"] as const;

export const fetchXLoops = () =>
  apiRequest<{ loops: XLoop[] }>("/api/x/loops");

export const createXLoop = (data: {
  name: string;
  interval_minutes: number;
  daily_limit: number;
}) => apiRequest<XLoop>("/api/x/loops", { method: "POST", body: data });

export const updateXLoop = (
  id: string,
  data: Partial<{ name: string; status: string; interval_minutes: number; daily_limit: number }>,
) => apiRequest<XLoop>(`/api/x/loops/${id}`, { method: "PATCH", body: data });

export const deleteXLoop = (id: string) =>
  apiRequest<{ message: string }>(`/api/x/loops/${id}`, { method: "DELETE" });

// ---- Scheduled posts ----

export const xScheduledQueryKey = ["x-scheduled"] as const;

export const fetchXScheduledPosts = () =>
  apiRequest<{ posts: XScheduledPost[] }>("/api/x/publications");

export const createXScheduledPost = (data: {
  text: string;
  scheduled_at: string;
  account_ids: string[];
  thread_items?: { text: string }[];
}) => apiRequest<XScheduledPost>("/api/x/publications", { method: "POST", body: data });

export const cancelXScheduledPost = (id: string) =>
  apiRequest<{ message: string }>(`/api/x/publications/${id}`, {
    method: "DELETE",
  });

export const rescheduleXPost = (id: string, scheduled_at: string) =>
  apiRequest<XScheduledPost>(`/api/x/publications/${id}/reschedule`, {
    method: "POST",
    body: { scheduled_at },
  });

// ---- API usage ----

export const xApiUsageQueryKey = ["x-api-usage"] as const;

export const fetchXApiUsage = () =>
  apiRequest<{ usage: XApiUsage[]; publishing_enabled: boolean }>("/api/x/admin/config-status");
