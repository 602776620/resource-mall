import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getAdminOrder, confirmOrder, revokeOrder } from "@/api/orders";
import { getErrorMessage } from "@/api/client";
import { useAsync } from "@/lib/useAsync";
import { formatFen } from "@/lib/money";
import { formatTime } from "@/lib/time";
import { Placeholder } from "@/components/Placeholder";

const STATUS_LABEL: Record<string, string> = {
  pending: "待支付",
  paid: "已支付",
  cancelled: "已取消",
  revoked: "已撤销",
};

const CHANNEL_LABEL: Record<string, string> = {
  wechat: "微信",
  alipay: "支付宝",
};

const formatSize = (bytes: number) =>
  bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;

export function AdminOrderDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [modal, setModal] = useState<"" | "confirm" | "revoke">("");
  const [channel, setChannel] = useState<"wechat" | "alipay">("wechat");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [modalErr, setModalErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  const { data, loading, error, reload } = useAsync(() => getAdminOrder(id!), [id]);

  if (!id) {
    return <Placeholder title="订单详情" note="未指定订单号。" />;
  }

  const copy = (text: string) => {
    void navigator.clipboard?.writeText(text).catch(() => {});
    setCopied(text);
    setTimeout(() => setCopied(null), 1500);
  };

  const openConfirm = () => {
    setChannel("wechat");
    setNote("");
    setModalErr(null);
    setModal("confirm");
  };

  const openRevoke = () => {
    setReason("");
    setModalErr(null);
    setModal("revoke");
  };

  const closeModal = () => setModal("");

  const submitConfirm = async () => {
    setBusy(true);
    setModalErr(null);
    try {
      await confirmOrder(id, channel, note.trim() || undefined);
      setModal("");
      reload();
    } catch (err) {
      setModalErr(getErrorMessage(err, "核销失败"));
      reload();
    } finally {
      setBusy(false);
    }
  };

  const submitRevoke = async () => {
    setBusy(true);
    setModalErr(null);
    try {
      await revokeOrder(id, reason.trim());
      setModal("");
      reload();
    } catch (err) {
      setModalErr(getErrorMessage(err, "撤销失败"));
      reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <h1 className="page-title">
        订单详情 <span className="mono">{id}</span>
        <button className="btn btn-sm copy-btn" onClick={() => copy(id)}>
          {copied === id ? "已复制" : "复制"}
        </button>
      </h1>
      <p className="muted">
        <Link to="/admin/orders">← 返回订单管理</Link>
      </p>

      {error ? (
        <div className="state-card">
          <p>加载失败：{error}</p>
          <button className="btn" onClick={reload}>重试</button>
        </div>
      ) : loading || !data ? (
        <div className="detail-loading">
          <div className="skeleton-line" />
          <div className="skeleton-line wide" />
        </div>
      ) : (
        <>
          <div className="admin-toolbar">
            {data.pay_status === "pending" ? (
              <button className="btn btn-primary" onClick={openConfirm}>
                核销
              </button>
            ) : null}
            {data.pay_status === "paid" ? (
              <button className="btn btn-danger" onClick={openRevoke}>
                撤销
              </button>
            ) : null}
          </div>

          <div className="detail-rows">
            <div className="kv">
              <span className="muted">订单号</span>
              <span className="mono">{data.order_no}</span>
            </div>
            <div className="kv">
              <span className="muted">商品</span>
              <span>{data.product_title}</span>
            </div>
            <div className="kv">
              <span className="muted">用户</span>
              <span>
                {data.username ?? `#${data.user_id}`}
                {data.email ? <span className="muted">（{data.email}）</span> : null}
              </span>
            </div>
            <div className="kv">
              <span className="muted">金额</span>
              <span>
                {data.discount_cents > 0 ? (
                  <s className="amount-original">{formatFen(data.original_cents)}</s>
                ) : null}{" "}
                <span className="amount">{formatFen(data.amount_cents)}</span>
                {data.discount_cents > 0 ? (
                  <span className="amount-discount">-{formatFen(data.discount_cents)}</span>
                ) : null}
              </span>
            </div>
            <div className="kv">
              <span className="muted">券码</span>
              <span className="mono">{data.coupon_code ?? "—"}</span>
            </div>
            <div className="kv">
              <span className="muted">状态</span>
              <span className="chip">{STATUS_LABEL[data.pay_status] ?? data.pay_status}</span>
            </div>
            <div className="kv">
              <span className="muted">支付渠道</span>
              <span>{data.pay_channel ? CHANNEL_LABEL[data.pay_channel] : "—"}</span>
            </div>
            <div className="kv">
              <span className="muted">文件</span>
              <span>
                {data.file_name ? (
                  <>
                    <span className="mono">{data.file_name}</span>{" "}
                    <span className="muted">
                      {data.file_size != null ? formatSize(data.file_size) : ""}
                    </span>
                  </>
                ) : (
                  "—"
                )}
              </span>
            </div>
            <div className="kv">
              <span className="muted">下载次数</span>
              <span>{data.download_count}</span>
            </div>
            <div className="kv">
              <span className="muted">创建时间</span>
              <span className="muted">{formatTime(data.created_at)}</span>
            </div>
            <div className="kv">
              <span className="muted">提交支付</span>
              <span className="muted">{formatTime(data.paid_submitted_at)}</span>
            </div>
            <div className="kv">
              <span className="muted">支付时间</span>
              <span className="muted">{formatTime(data.paid_at)}</span>
            </div>
            <div className="kv">
              <span className="muted">支付截止</span>
              <span className="muted">{formatTime(data.expire_at)}</span>
            </div>
            {data.pay_status === "revoked" ? (
              <>
                <div className="kv">
                  <span className="muted">撤销时间</span>
                  <span className="muted">{formatTime(data.revoked_at)}</span>
                </div>
                <div className="kv">
                  <span className="muted">撤销理由</span>
                  <span>{data.revoke_reason ?? "—"}</span>
                </div>
              </>
            ) : null}
          </div>

          {data.download_logs.length > 0 ? (
            <>
              <h3 className="card-title" style={{ marginTop: 20 }}>
                下载记录
              </h3>
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>时间</th>
                    <th>IP</th>
                    <th>用户代理</th>
                  </tr>
                </thead>
                <tbody>
                  {data.download_logs.map((log, i) => (
                    <tr key={i}>
                      <td className="muted">{formatTime(log.created_at)}</td>
                      <td className="mono">{log.ip ?? "—"}</td>
                      <td className="note-cell highlight-cell" title={log.user_agent ?? undefined}>
                        {log.user_agent ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : null}
        </>
      )}

      {modal === "confirm" ? (
        <div className="modal-mask" onClick={closeModal}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 className="modal-title">核销订单</h3>
            <p className="muted modal-desc">确认后订单立即变为已支付，用户即可下载。</p>
            <label className="field">
              <span>支付渠道</span>
              <select
                className="input channel-select"
                value={channel}
                onChange={(e) => setChannel(e.target.value as "wechat" | "alipay")}
              >
                <option value="wechat">微信</option>
                <option value="alipay">支付宝</option>
              </select>
            </label>
            <label className="field">
              <span>备注（可选）</span>
              <input
                className="input"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="如：电话核实 / 当面确认"
              />
            </label>
            {modalErr ? <p className="form-error">{modalErr}</p> : null}
            <div className="modal-actions">
              <button className="btn" onClick={closeModal}>取消</button>
              <button className="btn btn-primary" disabled={busy} onClick={() => void submitConfirm()}>
                {busy ? "核销中…" : "确认核销"}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {modal === "revoke" ? (
        <div className="modal-mask" onClick={closeModal}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 className="modal-title">撤销订单</h3>
            <p className="muted modal-desc">
              撤销后订单不可再核销，用户无法下载；理由不少于 5 个字，将记入审计日志。
            </p>
            <label className="field">
              <span>撤销理由（≥5 字）</span>
              <textarea
                className="input"
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="如：用户申请退款，已与对方电话确认"
              />
            </label>
            {modalErr ? <p className="form-error">{modalErr}</p> : null}
            <div className="modal-actions">
              <button className="btn" onClick={closeModal}>取消</button>
              <button
                className="btn btn-danger"
                disabled={busy || reason.trim().length < 5}
                onClick={() => void submitRevoke()}
              >
                {busy ? "撤销中…" : "确认撤销"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
