/**
 * 券码管理请求函数（04 §6 /admin/coupons，T08 后端 + T09 管理页）。统一经 client.http。
 */
import { http } from "@/api/client";

/** 券（04 §4 响应模型；列表裸数组）。 */
export interface Coupon {
  code: string;
  type: "fixed" | "percent";
  value: number; // fixed=分；percent=1~95
  max_uses: number;
  used_count: number;
  valid_from: string;
  valid_to: string;
  is_active: boolean;
  created_at: string;
}

/** 券使用明细行（join Order+User）。 */
export interface CouponUsage {
  order_no: string;
  username: string | null;
  discount_cents: number;
  used_at: string;
}

export interface CreateCouponsBody {
  type: "fixed" | "percent";
  value: number; // fixed=分>0；percent=1~95
  max_uses: number;
  valid_from: string; // ISO
  valid_to: string; // ISO，> valid_from
  count: number; // 1~100
}

/** 列表（?active= 过滤启用/停用）。 */
export function listCoupons(active?: boolean): Promise<Coupon[]> {
  return http
    .get<Coupon[]>("/admin/coupons", { params: active === undefined ? {} : { active } })
    .then((r) => r.data);
}

/** 批量生成，201 返回 { codes: string[] }。参数越界 → 422。 */
export function createCoupons(body: CreateCouponsBody): Promise<{ codes: string[] }> {
  return http.post<{ codes: string[] }>("/admin/coupons", body).then((r) => r.data);
}

/** 停用（已用订单不受影响）；不存在 → 404 COUPON_NOT_FOUND。 */
export function disableCoupon(code: string): Promise<Coupon> {
  return http.post<Coupon>(`/admin/coupons/${encodeURIComponent(code)}/disable`).then((r) => r.data);
}

/** 使用明细（裸数组）。 */
export function getCouponUsages(code: string): Promise<CouponUsage[]> {
  return http.get<CouponUsage[]>(`/admin/coupons/${encodeURIComponent(code)}/usages`).then((r) => r.data);
}
