import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { listAuditLogs, type AuditLogsParams } from "@/api/admin";
import { useAsync } from "@/lib/useAsync";
import { formatTime } from "@/lib/time";

const ACTIONS: { key: string; label: string }[] = [
  { key: "product.create", label: "product.create 新建资源" },
  { key: "product.update", label: "product.update 更新资源" },
  { key: "product.list", label: "product.list 上架资源" },
  { key: "product.unlist", label: "product.unlist 下架资源" },
  { key: "product.delete", label: "product.delete 删除资源" },
  { key: "order.confirm", label: "order.confirm 核销订单" },
  { key: "order.revoke", label: "order.revoke 撤销订单" },
  { key: "coupon.create", label: "coupon.create 生成券码" },
  { key: "coupon.disable", label: "coupon.disable 停用券码" },
  { key: "user.toggle", label: "user.toggle 禁用/启用用户" },
];

function toIso(v: string): string | undefined {
  if (!v) return undefined;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}

export function AdminAuditPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Number(searchParams.get("page") || 1);
  const action = searchParams.get("action") || "";
  const from = searchParams.get("from") || "";
  const to = searchParams.get("to") || "";

  const [inputAction, setInputAction] = useState(action);
  const [inputFrom, setInputFrom] = useState(from);
  const [inputTo, setInputTo] = useState(to);

  const doSearch = () => {
    const next = new URLSearchParams();
    if (inputAction) next.set("action", inputAction);
    const f = toIso(inputFrom);
    const t = toIso(inputTo);
    if (f) next.set("from", f);
    if (t) next.set("to", t);
    setSearchParams(next);
  };

  const setPage = (p: number) => {
    const next = new URLSearchParams(searchParams);
    if (p <= 1) next.delete("page");
    else next.set("page", String(p));
    setSearchParams(next);
  };

  const params: AuditLogsParams = {
    action: action || undefined,
    from: from || undefined,
    to: to || undefined,
    page,
    page_size: 20,
  };
  const { data, loading, error, reload } = useAsync(
    () => listAuditLogs(params),
    [JSON.stringify(params)],
  );

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / 20));

  return (
    <section>
      <h1 className="page-title">审计日志</h1>
      <div className="admin-toolbar">
        <select
          className="input channel-select"
          value={inputAction}
          onChange={(e) => setInputAction(e.target.value)}
        >
          <option value="">全部动作</option>
          {ACTIONS.map((a) => (
            <option key={a.key} value={a.key}>
              {a.label}
            </option>
          ))}
        </select>
        <input
          className="input datetime-local"
          type="datetime-local"
          value={inputFrom}
          onChange={(e) => setInputFrom(e.target.value)}
        />
        <span className="muted">至</span>
        <input
          className="input datetime-local"
          type="datetime-local"
          value={inputTo}
          onChange={(e) => setInputTo(e.target.value)}
        />
        <button className="btn" onClick={doSearch}>查询</button>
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
              <th>时间</th>
              <th>操作人</th>
              <th>动作</th>
              <th>对象</th>
              <th>理由</th>
              <th>IP</th>
            </tr>
          </thead>
          <tbody>
            {items.map((log) => (
              <tr key={log.id}>
                <td className="muted">{formatTime(log.created_at)}</td>
                <td>{log.admin_username ?? `#${log.admin_id}`}</td>
                <td className="mono">{log.action}</td>
                <td>
                  {log.target_type ? (
                    <span className="muted">
                      {log.target_type} #{log.target_id}
                    </span>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="note-cell highlight-cell" title={log.reason ?? ""}>
                  {log.reason ?? "—"}
                </td>
                <td className="muted">{log.ip ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="state-card">
          <p className="muted">暂无审计记录</p>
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
