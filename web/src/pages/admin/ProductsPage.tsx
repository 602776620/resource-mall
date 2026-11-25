import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getErrorMessage } from "@/api/client";
import {
  deleteAdminProduct,
  listAdminProducts,
  mediaUrl,
  setListed,
  type Product,
} from "@/api/products";
import { useAsync } from "@/lib/useAsync";
import { formatFen } from "@/lib/money";
import { formatTime } from "@/lib/time";

export function AdminProductsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Number(searchParams.get("page") || 1);
  const kw = searchParams.get("keyword") || "";
  const listed = searchParams.get("listed") || "";

  const [inputKw, setInputKw] = useState(kw);
  const [inputListed, setInputListed] = useState(listed);
  const [deleteTarget, setDeleteTarget] = useState<Product | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(searchParams);
    if (v === "") next.delete(k);
    else next.set(k, v);
    setSearchParams(next);
  };

  const doSearch = () => {
    const next = new URLSearchParams();
    if (inputKw.trim()) next.set("keyword", inputKw.trim());
    if (inputListed) next.set("listed", inputListed);
    setSearchParams(next);
  };

  const params = {
    keyword: kw || undefined,
    listed: listed === "true" ? true : listed === "false" ? false : undefined,
    page,
    page_size: 20,
  };
  const { data, loading, error, reload } = useAsync(
    () => listAdminProducts(params),
    [JSON.stringify(params)],
  );

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / 20));

  const onListed = async (p: Product, listed: boolean) => {
    try {
      await setListed(p.id, listed);
      setListError(null);
      reload();
    } catch (e) {
      setListError(getErrorMessage(e));
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteAdminProduct(deleteTarget.id);
      setDeleteTarget(null);
      reload();
    } catch (e) {
      // 409 HAS_ORDERS 等：保留弹层显示原因，不关窗
      setDeleteError(getErrorMessage(e));
    } finally {
      setDeleting(false);
    }
  };

  return (
    <section>
      <h1 className="page-title">资源管理</h1>
      <div className="admin-toolbar">
        <input
          className="input admin-search-input"
          placeholder="标题关键词"
          value={inputKw}
          onChange={(e) => setInputKw(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && doSearch()}
        />
        <select
          className="input channel-select"
          value={inputListed}
          onChange={(e) => setInputListed(e.target.value)}
        >
          <option value="">全部状态</option>
          <option value="true">已上架</option>
          <option value="false">未上架</option>
        </select>
        <button className="btn" onClick={doSearch}>搜索</button>
        <Link className="btn btn-primary" to="/admin/products/new">新建商品</Link>
      </div>

      {listError ? <p className="form-error">{listError}</p> : null}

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
              <th>封面</th>
              <th>标题</th>
              <th>分类</th>
              <th>价格</th>
              <th>状态</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((p) => (
              <tr key={p.id}>
                <td>
                  {p.cover_image ? (
                    <img className="cover-thumb" src={mediaUrl(p.cover_image)} alt="" />
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td className="note-cell highlight-cell" title={p.title}>
                  {p.title}
                </td>
                <td>{p.category}</td>
                <td className="highlight-cell">
                  {p.original_price_cents != null ? (
                    <s className="amount-original">{formatFen(p.original_price_cents)}</s>
                  ) : null}{" "}
                  <span className="amount">{formatFen(p.price_cents)}</span>
                </td>
                <td>
                  <span className="chip">{p.is_listed ? "已上架" : "未上架"}</span>
                </td>
                <td className="muted">{formatTime(p.created_at)}</td>
                <td className="row-actions">
                  <Link className="btn btn-sm" to={`/admin/products/${p.id}/edit`}>编辑</Link>
                  <button
                    className="btn btn-sm"
                    onClick={() => void onListed(p, !p.is_listed)}
                  >
                    {p.is_listed ? "下架" : "上架"}
                  </button>
                  <button
                    className="btn btn-sm btn-danger"
                    onClick={() => {
                      setDeleteError(null);
                      setDeleteTarget(p);
                    }}
                  >
                    删除
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="state-card">
          <p className="muted">暂无商品</p>
        </div>
      )}

      {totalPages > 1 ? (
        <div className="pagination">
          <button className="btn" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))}>
            上一页
          </button>
          <span className="muted">第 {page} / {totalPages} 页</span>
          <button
            className="btn"
            disabled={page >= totalPages}
            onClick={() => setParam("page", String(page + 1))}
          >
            下一页
          </button>
        </div>
      ) : null}

      {deleteTarget ? (
        <div className="modal-mask" onClick={() => setDeleteTarget(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 className="modal-title">删除商品</h3>
            <p className="muted modal-desc">
              确定删除「{deleteTarget.title}」？已产生订单的商品不可删除。
            </p>
            {deleteError ? <p className="form-error">{deleteError}</p> : null}
            <div className="modal-actions">
              <button className="btn" onClick={() => setDeleteTarget(null)}>取消</button>
              <button
                className="btn btn-danger"
                disabled={deleting}
                onClick={() => void confirmDelete()}
              >
                {deleting ? "删除中…" : "确认删除"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
