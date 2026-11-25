import { Link } from "react-router-dom";
import { getStats } from "@/api/admin";
import { useAsync } from "@/lib/useAsync";
import { formatFen } from "@/lib/money";

export function AdminOverviewPage() {
  const { data, loading, error, reload } = useAsync(() => getStats(), []);

  if (error) {
    return (
      <div className="state-card">
        <p>加载失败：{error}</p>
        <button className="btn" onClick={reload}>重试</button>
      </div>
    );
  }
  if (loading || !data) {
    return (
      <div className="detail-loading">
        <div className="skeleton-line" />
        <div className="skeleton-line wide" />
      </div>
    );
  }

  const stats = [
    { label: "今日订单", value: String(data.today_orders) },
    { label: "待核销", value: String(data.pending_review) },
    { label: "在售商品", value: String(data.listed_products) },
    { label: "本周 GMV", value: formatFen(data.week_gmv_cents) },
  ];

  const links = [
    { to: "/admin/products", label: "资源管理" },
    { to: "/admin/orders", label: "订单管理" },
    { to: "/admin/orders/reconcile", label: "核销工作台" },
    { to: "/admin/coupons", label: "券码管理" },
    { to: "/admin/users", label: "用户管理" },
    { to: "/admin/audit", label: "审计日志" },
  ];

  return (
    <section>
      <h1 className="page-title">概览</h1>
      <div className="stat-grid">
        {stats.map((s) => (
          <div className="stat-card" key={s.label}>
            <span className="muted">{s.label}</span>
            <strong>{s.value}</strong>
          </div>
        ))}
      </div>
      <div className="card">
        <h3 className="card-title">快捷入口</h3>
        <div className="admin-toolbar">
          {links.map((l) => (
            <Link className="btn" key={l.to} to={l.to}>
              {l.label}
            </Link>
          ))}
        </div>
        <p className="muted">待核销 = 已提交支付的待支付订单数；本周 GMV 按已核销订单统计。</p>
      </div>
    </section>
  );
}
