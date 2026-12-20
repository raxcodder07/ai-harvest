import { z } from "zod";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ?? "http://127.0.0.1:8000/api/v1";

export const HealthSchema = z.object({
  status: z.string(),
  service: z.string(),
  version: z.string(),
  profile: z.string(),
  environment: z.string(),
  timestamp: z.string(),
});

export const ReadinessSchema = z.object({
  status: z.string(),
  version: z.string(),
  profile: z.string(),
  checks: z.object({
    database: z.object({ ok: z.boolean(), dialect: z.string() }),
    providers: z.object({ ok: z.boolean(), configured_count: z.number(), note: z.string() }),
    memory_guard: z.object({
      ok: z.boolean(),
      available_mib: z.number(),
      can_launch_browser: z.boolean(),
      can_launch_local_model: z.boolean(),
    }),
  }),
  timestamp: z.string(),
});

export const SystemResourcesSchema = z.object({
  timestamp: z.string(),
  profile: z.string(),
  os: z.object({
    system: z.string(),
    release: z.string(),
    machine: z.string(),
    python_version: z.string(),
  }),
  cpu: z.object({
    physical_cores: z.number(),
    logical_cores: z.number(),
    usage_percent: z.number(),
  }),
  memory: z.object({
    total_mib: z.number(),
    used_mib: z.number(),
    available_mib: z.number(),
    usage_percent: z.number(),
  }),
  swap: z.object({
    total_mib: z.number(),
    used_mib: z.number(),
    free_mib: z.number(),
    usage_percent: z.number(),
  }),
  disk: z.object({
    mount: z.string(),
    total_gib: z.number(),
    used_gib: z.number(),
    free_gib: z.number(),
    usage_percent: z.number(),
  }),
  gpu: z.object({
    cuda_available: z.boolean(),
    rocm_available: z.boolean(),
    dri_present: z.boolean(),
    accelerated_inference: z.boolean(),
    mode: z.string(),
  }),
  tools: z.record(z.boolean()),
  guards: z.object({
    min_free_ram_mib_for_browser: z.number(),
    min_free_ram_mib_for_local_model: z.number(),
    can_launch_browser: z.boolean(),
    can_launch_local_model: z.boolean(),
    max_concurrent_subtasks: z.number(),
    max_browser_contexts: z.number(),
  }),
});

export const UserSchema = z.object({
  id: z.string(),
  email: z.string(),
  display_name: z.string(),
  is_active: z.boolean(),
  is_superadmin: z.boolean(),
  created_at: z.string(),
});

export const WorkspaceSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  name: z.string(),
  slug: z.string(),
  role: z.string(),
  execution_mode: z.string(),
  routing_mode: z.string(),
  privacy_policy: z.string(),
  created_at: z.string(),
});

export const AuthResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.string(),
  expires_at: z.string(),
  user: UserSchema,
  default_workspace: WorkspaceSchema.nullable(),
});

export const AuditLogSchema = z.object({
  id: z.number(),
  workspace_id: z.string().nullable(),
  actor_type: z.string(),
  actor_id: z.string(),
  action: z.string(),
  resource: z.string(),
  decision: z.string(),
  risk_level: z.string(),
  redacted_params: z.record(z.unknown()),
  result_status: z.string(),
  created_at: z.string(),
});

export type HealthData = z.infer<typeof HealthSchema>;
export type ReadinessData = z.infer<typeof ReadinessSchema>;
export type SystemResourcesData = z.infer<typeof SystemResourcesSchema>;
export type UserData = z.infer<typeof UserSchema>;
export type WorkspaceData = z.infer<typeof WorkspaceSchema>;
export type AuthResponseData = z.infer<typeof AuthResponseSchema>;
export type AuditLogData = z.infer<typeof AuditLogSchema>;

async function fetchJson<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const msg =
      body?.error?.message ??
      (typeof body?.detail === "string" ? body.detail : `Request failed (${res.status})`);
    throw new Error(msg);
  }
  return schema.parse(body);
}

export const api = {
  getHealth: () => fetchJson("/health", HealthSchema),
  getReadiness: () => fetchJson("/health/ready", ReadinessSchema),
  getResources: () => fetchJson("/system/resources", SystemResourcesSchema),
  register: (payload: {
    email: string;
    display_name: string;
    password: string;
    organization_name: string;
  }) =>
    fetchJson("/auth/register", AuthResponseSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    fetchJson("/auth/login", AuthResponseSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logout: (token: string) =>
    fetchJson("/auth/logout", z.object({ status: z.string() }), { method: "POST" }, token),
  me: (token: string) => fetchJson("/auth/me", UserSchema, {}, token),
  listWorkspaces: (token: string) => fetchJson("/workspaces", z.array(WorkspaceSchema), {}, token),
  createWorkspace: (
    token: string,
    payload: {
      name: string;
      execution_mode: string;
      routing_mode: string;
      privacy_policy: string;
    },
  ) =>
    fetchJson(
      "/workspaces",
      WorkspaceSchema,
      { method: "POST", body: JSON.stringify(payload) },
      token,
    ),
  updatePolicy: (
    token: string,
    workspaceId: string,
    payload: { execution_mode?: string; routing_mode?: string; privacy_policy?: string },
  ) =>
    fetchJson(
      `/workspaces/${workspaceId}/policy`,
      WorkspaceSchema,
      { method: "PATCH", body: JSON.stringify(payload) },
      token,
    ),
  listAuditLogs: (token: string, workspaceId: string) =>
    fetchJson(`/workspaces/${workspaceId}/audit-logs?limit=25`, z.array(AuditLogSchema), {}, token),
};
