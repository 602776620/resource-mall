import { Fragment, useState } from "react";
import {
  createCoupons,
  listCoupons,
  disableCoupon,
  getCouponUsages,
  type CouponUsage,
} from "@/api/coupons";
import { getErrorMessage } from "@/api/client";
import { useAsync } from "@/lib/useAsync";
import { formatFen, yuanToFen } from "@/lib/money";
import { formatTime } from "@/lib/time";

export function AdminCouponsPage() {
  // 生成表单
  const [type, setType] = useState<"fixed" | "percent">("fixed");
  const [valueStr, setValueStr] = useState("");
  const [maxUses, setMaxUses] = useState("1");
  const [validFrom, setValidFrom] = useState("");
  const [validTo, setValidTo] = useState("");
  const [count, setCount] = useState("1");
  const [formErr, setFormErr] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);

  // 列表
  const [active, setActive] = useState<"all" | "true" | "false">("all");
  const { data, loading, error, reload } = useAsync(
    () => listCoupons(active === "all" ? undefined : active === "true"),
    [active],
  );

  // 停用弹窗
  const [disableCode, setDisableCode] = useState<string | null>(null);
  const [disableErr, setDisableErr] = useState<string | null>(null);
  const [disableBusy, setDisableBusy] = useState(false);

  // 使用明细
  const [expandedCode, setExpandedCode] = useState<string | null>(null);
  const [usages, setUsages] = useState<Record<string, CouponUsage[] | null>>({});
  const [usageErr, setUsageErr] = useState<string | null>(null);

  const [copied, setCopied] = useState<string | null>(null);
  const copy = (text: string) => {
    void navigator.clipboard?.writeText(text).catch(() => {});
    setCopied(text);
    setTimeout(() => setCopied(null), 1500);
  };

  const submitCreate = async () => {
    setFormErr(null);
    setCodes(null);
    let value: number;
    if (type === "fixed") {
      try {
        value = yuanToFen(valueStr.trim());
      } catch {
        setFormErr("固定金额格式不正确，如 10 或 10.50");
        return;
      }
      if (value <= 0) {
        setFormErr("固定金额必须大于 0");
        return;
      }
    } else {
      const p = Number(valueStr);
      if (!Number.isInteger(p) || p < 1 || p > 95) {
        setFormErr("百分比必须为 1~95 的整数");
        return;
      }
      value = p;
    }
    const maxUsesNum = Number(maxUses);
    if (!Number.isInteger(maxUsesNum) || maxUsesNum < 1) {
      setFormErr("使用上限必须为 ≥1 的整数");
      return;
    }
    const countNum = Number(count);
    if (!Number.isInteger(countNum) || countNum < 1 || countNum > 100) {
      setFormErr("生成数量必须为 1~100 的整数");
      return;
    }
    if (!validFrom || !validTo) {
      setFormErr("请选择生效时间与到期时间");
      return;
    }
    const fromIso = new Date(validFrom).toISOString();
    const toIso = new Date(validTo).toISOString();
    if (new Date(toIso) <= new Date(fromIso)) {
      setFormErr("到期时间必须晚于生效时间");
      return;
    }
    setSubmitting(true);
    try {
      const res = await createCoupons({
        type,
        value,
        max_uses: maxUsesNum,
        valid_from: fromIso,
        valid_to: toIso,
        count: countNum,
      });
      setCodes(res.codes);
      reload();
    } catch (err) {
      setFormErr(getErrorMessage(err, "生成失败"));
    } finally {
      setSubmitting(false);
    }
  };

  const openDisable = (code: string) => {
    setDisableCode(code);
    setDisableErr(null);
  };

  const confirmDisable = async () => {
    if (!disableCode) return;
    setDisableBusy(true);
    setDisableErr(null);
    try {
      await disableCoupon(disableCode);
      setDisableCode(null);
      reload();
    } catch (err) {
      setDisableErr(getErrorMessage(err, "停用失败"));
    } finally {
      setDisableBusy(false);
    }
  };

  const toggleUsage = (code: string) => {
    if (expandedCode === code) {
      setExpandedCode(null);
      return;
    }
    setExpandedCode(code);
    setUsageErr(null);
    if (usages[code] === undefined) {
      setUsages((prev) => ({ ...prev, [code]: null }));
      getCouponUsages(code)
        .then((rows) => setUsages((prev) => ({ ...prev, [code]: rows })))
        .catch((err) => {
          setUsageErr(getErrorMessage(err, "加载使用明细失败"));
          setUsages((prev) => {
            const next = { ...prev };
            delete next[code];
            return next;
          });
        });
    }
  };

  const items = data ?? [];

  return (
    <section>
      <h1 className="page-title">券码管理</h1>

      <div className="card">
        <h3 className="card-title">生成券码</h3>
        <div className="form-grid">
          <label className="field">
            <span>类型</span>
            <select
              className="input"
              value={type}
              onChange={(e) => setType(e.target.value as "fixed" | "percent")}
            >
              <option value="fixed">固定金额</option>
              <option value="percent">百分比折扣</option>
            </select>
          </label>
          <label className="field">
            <span>{type === "fixed" ? "金额（元）" : "折扣比例（1~95，整数）"}</span>
            <input
              className="input"
              type={type === "fixed" ? "text" : "number"}
              min={1}
              max={95}
              placeholder={type === "fixed" ? "如 10 或 10.50" : "如 85"}
              value={valueStr}
              onChange={(e) => setValueStr(e.target.value)}
            />
          </label>
          <label className="field">
            <span>使用上限</span>
            <input
              className="input"
              type="number"
              min={1}
              value={maxUses}
              onChange={(e) => setMaxUses(e.target.value)}
            />
          </label>
          <label className="field">
            <span>生成数量（1~100）</span>
            <input
              className="input"
              type="number"
              min={1}
              max={100}
              value={count}
              onChange={(e) => setCount(e.target.value)}
            />
          </label>
          <label className="field">
            <span>生效时间</span>
            <input
              className="input datetime-local"
              type="datetime-local"
              value={validFrom}
              onChange={(e) => setValidFrom(e.target.value)}
            />
          </label>
          <label className="field">
            <span>到期时间</span>
            <input
              className="input datetime-local"
              type="datetime-local"
              value={validTo}
              onChange={(e) => setValidTo(e.target.value)}
            />
          </label>
          <div className="form-wide">
            <button className="btn btn-primary" disabled={submitting} onClick={() => void submitCreate()}>
              {submitting ? "生成中…" : "生成券码"}
            </button>
          </div>
        </div>
        {formErr ? <p className="form-error">{formErr}</p> : null}
        {codes && codes.length > 0 ? (
          <>
            <p className="muted">本次生成 {codes.length} 个券码：</p>
            <div className="codes-box">
              {codes.map((code) => (
                <div className="code-row" key={code}>
                  <span className="mono">{code}</span>
                  <button className="btn btn-sm copy-btn" onClick={() => copy(code)}>
                    {copied === code ? "已复制" : "复制"}
                  </button>
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>

      <div className="card">
        <h3 className="card-title">券码列表</h3>
        <div className="admin-toolbar">
          <select
            className="input channel-select"
            value={active}
            onChange={(e) => setActive(e.target.value as "all" | "true" | "false")}
          >
            <option value="all">全部</option>
            <option value="true">启用</option>
            <option value="false">停用</option>
          </select>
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
                <th>券码</th>
                <th>面值</th>
                <th>用量</th>
                <th>有效期</th>
                <th>状态</th>
                <th>创建时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <Fragment key={c.code}>
                  <tr key={c.code}>
                    <td className="mono">
                      {c.code}{" "}
                      <button className="btn btn-sm copy-btn" onClick={() => copy(c.code)}>
                        {copied === c.code ? "已复制" : "复制"}
                      </button>
                    </td>
                    <td className="highlight-cell">
                      {c.type === "fixed" ? formatFen(c.value) : `${c.value}%`}
                    </td>
                    <td>{c.used_count}/{c.max_uses}</td>
                    <td className="muted">
                      {formatTime(c.valid_from)} ~ {formatTime(c.valid_to)}
                    </td>
                    <td>
                      <span className="chip">{c.is_active ? "启用" : "停用"}</span>
                    </td>
                    <td className="muted">{formatTime(c.created_at)}</td>
                    <td className="row-actions">
                      <button
                        className="btn btn-sm btn-danger"
                        disabled={!c.is_active}
                        onClick={() => openDisable(c.code)}
                      >
                        停用
                      </button>
                      <button className="btn btn-sm" onClick={() => toggleUsage(c.code)}>
                        {expandedCode === c.code ? "收起明细" : "明细"}
                      </button>
                    </td>
                  </tr>
                  {expandedCode === c.code ? (
                    <tr key={`${c.code}-usage`}>
                      <td colSpan={7}>
                        {usages[c.code] === null ? (
                          <p className="muted">加载使用明细中…</p>
                        ) : usages[c.code] === undefined && usageErr ? (
                          <p className="form-error">{usageErr}</p>
                        ) : (usages[c.code] ?? []).length === 0 ? (
                          <p className="muted">暂无使用记录</p>
                        ) : (
                          <table className="admin-table">
                            <thead>
                              <tr>
                                <th>订单号</th>
                                <th>用户</th>
                                <th>抵扣金额</th>
                                <th>使用时间</th>
                              </tr>
                            </thead>
                            <tbody>
                              {(usages[c.code] ?? []).map((u) => (
                                <tr key={u.order_no}>
                                  <td className="mono">{u.order_no}</td>
                                  <td>{u.username ?? "—"}</td>
                                  <td className="amount">{formatFen(u.discount_cents)}</td>
                                  <td className="muted">{formatTime(u.used_at)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        )}
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="state-card">
            <p className="muted">暂无券码，先在上方生成一批。</p>
          </div>
        )}
      </div>

      {disableCode ? (
        <div className="modal-mask" onClick={() => setDisableCode(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 className="modal-title">停用券码</h3>
            <p className="muted modal-desc">
              停用后该券码不能用于新订单，已使用的订单不受影响。券码：
              <span className="mono"> {disableCode}</span>
            </p>
            {disableErr ? <p className="form-error">{disableErr}</p> : null}
            <div className="modal-actions">
              <button className="btn" onClick={() => setDisableCode(null)}>取消</button>
              <button
                className="btn btn-danger"
                disabled={disableBusy}
                onClick={() => void confirmDisable()}
              >
                {disableBusy ? "停用中…" : "确认停用"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
