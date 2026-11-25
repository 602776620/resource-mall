import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getErrorMessage } from "@/api/client";
import {
  createAdminProduct,
  getAdminProduct,
  getCategories,
  updateAdminProduct,
  type Category,
} from "@/api/products";
import { useAsync } from "@/lib/useAsync";
import { fenToYuan, yuanToFen } from "@/lib/money";

export function AdminProductFormPage() {
  const { id } = useParams<{ id: string }>();
  const isEdit = Boolean(id);
  const navigate = useNavigate();

  const [title, setTitle] = useState("");
  const [subtitle, setSubtitle] = useState("");
  const [category, setCategory] = useState("");
  const [tags, setTags] = useState("");
  const [price, setPrice] = useState("");
  const [originalPrice, setOriginalPrice] = useState("");
  const [description, setDescription] = useState("");
  const [listed, setListed] = useState(false);
  const [cover, setCover] = useState<File | null>(null);
  const [previewImages, setPreviewImages] = useState<File[] | null>(null);
  const [previewFiles, setPreviewFiles] = useState<File[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [prefilled, setPrefilled] = useState(false);

  const { data: product } = useAsync(
    () => (id ? getAdminProduct(id) : Promise.resolve(null)),
    [id],
  );
  const { data: categories } = useAsync<Category[]>(() => getCategories(), []);

  useEffect(() => {
    if (product && !prefilled) {
      setTitle(product.title);
      setSubtitle(product.subtitle ?? "");
      setCategory(product.category);
      setTags(product.tags.join(", "));
      setPrice(fenToYuan(product.price_cents));
      setOriginalPrice(product.original_price_cents != null ? fenToYuan(product.original_price_cents) : "");
      setDescription(product.description ?? "");
      setListed(product.is_listed);
      setPrefilled(true);
    }
  }, [product, prefilled]);

  const tagCount = tags
    .split(/[,，]/)
    .map((t) => t.trim())
    .filter(Boolean).length;

  const submit = async (finalListed: boolean) => {
    setFormError(null);

    const t = title.trim();
    if (!t) return setFormError("请填写标题");
    if (t.length > 120) return setFormError("标题最多 120 字");
    if (!category) return setFormError("请选择分类");

    let priceFen: number;
    try {
      priceFen = yuanToFen(price.trim());
    } catch {
      return setFormError("价格格式不正确（元，最多两位小数）");
    }
    if (priceFen <= 0) return setFormError("价格必须大于 0");

    let originalFen: number | null = null;
    if (originalPrice.trim() !== "") {
      try {
        originalFen = yuanToFen(originalPrice.trim());
      } catch {
        return setFormError("原价格式不正确（元，最多两位小数）");
      }
    }

    const tagList = tags
      .split(/[,，]/)
      .map((x) => x.trim())
      .filter(Boolean);
    if (tagList.length > 20) return setFormError("标签最多 20 个");

    const fd = new FormData();
    fd.append("title", t);
    if (subtitle.trim()) fd.append("subtitle", subtitle.trim());
    fd.append("category", category);
    if (tagList.length > 0) fd.append("tags", tagList.join(","));
    fd.append("price_cents", String(priceFen));
    if (originalFen != null) fd.append("original_price_cents", String(originalFen));
    if (description.trim()) fd.append("description", description.trim());
    fd.append("listed", finalListed ? "true" : "false");
    if (cover) fd.append("cover", cover);
    if (previewImages) {
      for (const f of previewImages) fd.append("preview_images", f);
    }
    if (previewFiles) {
      for (const f of previewFiles) fd.append("preview_files", f);
    }
    if (file) fd.append("file", file);

    setSubmitting(true);
    try {
      if (id) {
        await updateAdminProduct(id, fd);
      } else {
        await createAdminProduct(fd);
      }
      navigate("/admin/products");
    } catch (e) {
      setFormError(getErrorMessage(e));
      setSubmitting(false);
    }
  };

  return (
    <section>
      <h1 className="page-title">{isEdit ? `编辑商品 #${id}` : "新建商品"}</h1>

      {formError ? <p className="form-error">{formError}</p> : null}
      {tagCount > 20 ? (
        <p className="form-error">标签已 {tagCount} 个，最多 20 个</p>
      ) : null}

      <div className="card">
        <h3 className="card-title">基本信息</h3>
        <div className="form-grid">
          <label className="field">
            <span>标题（必填，1~120 字）</span>
            <input
              className="input"
              value={title}
              maxLength={120}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label className="field">
            <span>副标题</span>
            <input className="input" value={subtitle} onChange={(e) => setSubtitle(e.target.value)} />
          </label>
          <label className="field">
            <span>分类（必填）</span>
            <select
              className="input"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="" disabled>
                选择分类
              </option>
              {(categories ?? []).map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>标签（逗号分隔，最多 20 个）</span>
            <input
              className="input"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
            />
          </label>
          <label className="field">
            <span>价格（元，必填）</span>
            <input
              className="input"
              value={price}
              inputMode="decimal"
              onChange={(e) => setPrice(e.target.value)}
            />
          </label>
          <label className="field">
            <span>原价（元，可选）</span>
            <input
              className="input"
              value={originalPrice}
              inputMode="decimal"
              onChange={(e) => setOriginalPrice(e.target.value)}
            />
          </label>
          <label className="field form-wide">
            <span>描述</span>
            <textarea
              className="input"
              rows={5}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
          <label className="check-label">
            <input
              type="checkbox"
              checked={listed}
              onChange={(e) => setListed(e.target.checked)}
            />
            上架（保存后立即对用户可见）
          </label>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title">
          封面与文件{isEdit ? "（留空则保持原文件不变）" : ""}
        </h3>
        <div className="form-grid">
          <label className="field">
            <span>封面图（≤5MB）</span>
            <input
              className="input"
              type="file"
              accept="image/*"
              onChange={(e) => setCover(e.target.files?.[0] ?? null)}
            />
          </label>
          <label className="field">
            <span>预览图片（≤9 张）</span>
            <input
              className="input"
              type="file"
              accept="image/*"
              multiple
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                setPreviewImages(files.length > 0 ? files.slice(0, 9) : null);
              }}
            />
          </label>
          <label className="field">
            <span>预览文件（≤3 个，单个 ≤20MB）</span>
            <input
              className="input"
              type="file"
              multiple
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                setPreviewFiles(files.length > 0 ? files.slice(0, 3) : null);
              }}
            />
          </label>
          <label className="field">
            <span>资源文件（≤2GB）</span>
            <input
              className="input"
              type="file"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
        </div>
      </div>

      <div className="admin-toolbar">
        <button
          className="btn btn-primary"
          disabled={submitting}
          onClick={() => void submit(listed)}
        >
          {submitting ? "保存中…" : "保存"}
        </button>
        <button
          className="btn btn-primary"
          disabled={submitting}
          onClick={() => void submit(true)}
        >
          {submitting ? "保存中…" : "保存并上架"}
        </button>
        <Link className="btn btn-ghost" to="/admin/products">取消</Link>
      </div>
    </section>
  );
}
