import { useState } from "react";
import { listAdminUsers, toggleUser, type AdminUser } from "@/api/admin";
import { getErrorMessage } from "@/api/client";
import { useAsync } from "@/lib/useAsync";
import { formatTime } from "@/lib/time";

export function AdminUsersPage() {
  const [kw, setKw] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [togglingId, setTogglingId] = useState<number | null>(null);

  const { data, loading, error, reload } = useAsync(
    () => listAdminUsers(kw.trim() || undefined),
    [kw],
  );

  const items = data ?? [];

  const doToggle = async (u: AdminUser) => {
    setTogglingId(u.id);
    setActionError(null);
    try {
      await toggleUser(u.id);
      await reload();
    } catch (err) {
      setActionError(getErrorMessage(err, "操作失败"));
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <section>
      <h1 className="page-title">用户管理</h1>
      <div className="admin-toolbar">
        <input
          className="input admin-search-input"
          placeholder="用户名 / 邮箱（模糊）"
          value={kw}
          onChange={(e) => setKw(e.target.value)}
        />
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
              <th>用户名</th>
              <th>ID</th>
              <th>邮箱</th>
              <th>角色</th>
              <th>状态</th>
              <th>订单数</th>
              <th>注册时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((u) => (
              <tr key={u.id}>
                <td>{u.username ?? "—"}</td>
                <td className="muted mono">#{u.id}</td>
                <td>{u.email ?? "—"}</td>
                <td>
                  {u.is_admin ? <span className="chip">管理员</span> : "—"}
                </td>
                <td>
                  <span className="chip">{u.is_active ? "启用" : "停用"}</span>
                </td>
                <td>{u.order_count}</td>
                <td className="muted">{formatTime(u.created_at)}</td>
                <td className="row-actions">
                  {u.is_active ? (
                    <button
                      className="btn-sm btn-danger"
                      disabled={togglingId === u.id}
                      onClick={() => void doToggle(u)}
                    >
                      {togglingId === u.id ? "禁用中…" : "禁用"}
                    </button>
                  ) : (
                    <button
                      className="btn-sm"
                      disabled={togglingId === u.id}
                      onClick={() => void doToggle(u)}
                    >
                      {togglingId === u.id ? "启用中…" : "启用"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="state-card">
          <p className="muted">暂无用户</p>
        </div>
      )}

      {actionError ? <p className="form-error">{actionError}</p> : null}
    </section>
  );
}
