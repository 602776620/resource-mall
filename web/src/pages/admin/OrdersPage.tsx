import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { listAdminOrders, type PayStatus } from "@/api/orders";
import { useAsync } from "@/lib/useAsync";
import { formatFen } from "@/lib/money";
import { formatTime } from "@/lib/time";

interface TabDef {
  key: string;
  label: string;
  status?: PayStatus;
  submitted?: boolean;
}

const TABS: TabDef[] = [
  { key: "", label: "全部" },
  { key: "pending", label: "待支付", status: "pending" },
  { key: "pending_submitted", label: "待核销", status: "pending", submitted: true },
  { key: "paid", label: "已支付", status: "paid" },
  { key: "cancelled", label: "已取消", status: "cancelled" },
  { key: "revoked", label: "已撤销", status: "revoked" },
];

const STATUS_LABEL: Record<PayStatus, string> = {
  pending: "待支付",
  paid: "已支付",
  cancelled: "已取消",
  revoked: "已撤销",
};

export function AdminOrdersPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Number(searchParams.get("page") || 1);
  const tab = searchParams.get("tab") || "";
  const orderNo = searchParams.get("order_no") || "";
  const user = searchParams.get("user") || "";

  const [inputOrderNo, setInputOrderNo] = useState(orderNo);
  const [inputUser, setInputUser] = useState(user);

  const doSearch = (tabOverride?: string, orderNoOverride?: string, userOverride?: string) => {
    const t = tabOverride ?? tab;
    const o = orderNoOverride ?? inputOrderNo;
    const u = userOverride ?? inputUser;
    const next = new URLSearchParams();
    if (t) next.set("tab", t);
    if (o.trim()) next.set("order_no", o.trim());
    if (u.trim()) next.set("user", u.trim());
    setSearchParams(next);
  };

  const setPage = (p: number) => {
    const next = new URLSearchParams(searchParams);
    if (p <= 1) next.delete("page");
    else next.set("page", String(p));
    setSearchParams(next);
  };

  const tabDef = TABS.find((t) => t.key === tab) ?? { key: "", label: "全部" };
  const params = {
    status: tabDef.status,
    submitted: tabDef.submitted,
    order_no: orderNo || undefined,
    user: user || undefined,
    page,
    page_size: 20,
  };
  const { data, loading, error, reload } = useAsync(
    () => listAdminOrders(params),
    [JSON.stringify(params)],
  );

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / 20));

  return (
    <section>
      <h1 className="page-title">订单管理</h1>
      <div className="orders-tabs">
        {TABS.map((t) => (
          <button
            key={t.key}
            className={tab === t.key ? "tab active" : "tab"}
            onClick={() => doSearch(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="admin-toolbar">
        <input
          className="input admin-search-input"
          placeholder="订单号（精确）"
          value={inputOrderNo}
          onChange={(e) => setInputOrderNo(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && doSearch()}
        />
        <input
          className="input admin-search-input"
          placeholder="用户名（模糊）"
          value={inputUser}
          onChange={(e) => setInputUser(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && doSearch()}
        />
        <button className="btn" onClick={() => doSearch()}>搜索</button>
        <Link className="btn" to="/admin/orders/reconcile">进入核销工作台 →</Link>
      </div>

      {error ? (
        <div className="state-card">
          <p>加载失败：{error}</p>
          <button className="btn" onClick={reload}>重试</button>
        </div>
      ) : loading ? (
        <div className="detail-loading">
          <div className="skeleton-line" />
          <div className="skeleton-line wide" />
        </div>
      ) : items.length > 0 ? (
        <table className="admin-table">
          <thead>
            <tr>
              <th>订单号</th>
              <th>商品</th>
              <th>用户</th>
              <th>金额</th>
              <th>状态</th>
              <th>创建时间</th>
            </tr>
          </thead>
          <tbody>
            {items.map((o) => (
              <tr key={o.order_no}>
                <td className="mono">
                  <Link to={`/admin/orders/${o.order_no}`}>{o.order_no}</Link>
                </td>
                <td className="note-cell highlight-cell" title={o.product_title}>
                  {o.product_title}
                </td>
                <td>{o.username ?? `#${o.user_id}`}</td>
                <td className="highlight-cell">
                  {o.discount_cents > 0 ? (
                    <s className="amount-original">{formatFen(o.original_cents)}</s>
                  ) : null}{" "}
                  <span className="amount">{formatFen(o.amount_cents)}</span>
                </td>
                <td>
                  <span className="chip">{STATUS_LABEL[o.pay_status]}</span>
                </td>
                <td className="muted">{formatTime(o.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="state-card">
          <p className="muted">暂无订单</p>
        </div>
      )}

      {totalPages > 1 ? (
        <div className="pagination">
          <button className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            上一页
          </button>
          <span className="muted">第 {page} / {totalPages} 页</span>
          <button
            className="btn"
            disabled={page >= totalPages}
            onClick={() => setPage(page + 1)}
          >
            下一页
          </button>
        </div>
      ) : null}
    </section>
  );
}
