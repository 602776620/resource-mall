/**
 * 管理后台请求函数（04 §6）：概览 /stats、用户 /users、审计 /audit。统一经 client.http。
 */
import { http } from "@/api/client";
import type { Paginated } from "@/api/types";

/** 概览四数（04 §6 /admin/stats，T09 新增后端）。 */
export interface StatsOut {
  today_orders: number;
  pending_review: number;
  listed_products: number;
  week_gmv_cents: number;
}

/** 用户列表行（04 §6 /admin/users；裸数组，非分页）。 */
export interface AdminUser {
  id: number;
  username: string | null;
  email: string | null;
  is_admin: boolean;
  is_active: boolean;
  created_at: string;
  order_count: number;
}

/** 审计日志行（04 §6 /admin/audit）。操作人 username 已 join；admin 被删时为 null。 */
export interface AuditLog {
  id: number;
  admin_id: number | null;
  admin_username: string | null;
  action: string;
  target_type: string | null;
  target_id: number | null;
  reason: string | null;
  ip: string | null;
  created_at: string;
}

export interface AuditLogsParams {
  action?: string;
  /** ISO 时间窗起点 [from, ...) */
  from?: string;
  /** ISO 时间窗终点 [from, to) */
  to?: string;
  page?: number;
  page_size?: number;
}

export function getStats(): Promise<StatsOut> {
  return http.get<StatsOut>("/admin/stats").then((r) => r.data);
}

export function listAdminUsers(keyword?: string): Promise<AdminUser[]> {
  return http
    .get<AdminUser[]>("/admin/users", { params: keyword ? { keyword } : {} })
    .then((r) => r.data);
}

/** 启用/禁用（仅翻 is_active）；禁止自己 / 最后一个启用管理员 → 409 CONFLICT。 */
export function toggleUser(user_id: number): Promise<AdminUser> {
  return http.post<AdminUser>(`/admin/users/${user_id}/toggle`).then((r) => r.data);
}

export function listAuditLogs(params: AuditLogsParams = {}): Promise<Paginated<AuditLog>> {
  return http.get<Paginated<AuditLog>>("/admin/audit", { params }).then((r) => r.data);
}
