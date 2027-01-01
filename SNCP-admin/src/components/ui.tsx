// 基础 UI 组件：统一反馈、内容容器、表单与对话框行为

import { clsx } from 'clsx';
import { AlertCircle, ChevronLeft, ChevronRight, Inbox, LoaderCircle, Network, RefreshCw, X } from 'lucide-react';
import { animate, motion, useMotionValue, useMotionValueEvent, useReducedMotion } from 'motion/react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { assetUrl } from '../lib/assets';

export function AnimatedNumber({
  value,
  suffix = '',
  decimals = 0,
  formatter,
}: {
  value: number | null | undefined;
  suffix?: string;
  decimals?: number;
  formatter?: (value: number) => string;
}) {
  const reducedMotion = useReducedMotion();
  const motionValue = useMotionValue(0);
  const [display, setDisplay] = useState(reducedMotion ? value ?? 0 : 0);

  useMotionValueEvent(motionValue, 'change', setDisplay);
  useEffect(() => {
    if (value == null) return;
    if (reducedMotion) {
      motionValue.set(value);
      return;
    }
    const controls = animate(motionValue, value, { duration: 0.82, ease: [0.16, 1, 0.3, 1] });
    return () => controls.stop();
  }, [motionValue, reducedMotion, value]);

  if (value == null) return <>—</>;
  const text = formatter
    ? formatter(display)
    : display.toLocaleString('zh-CN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return <motion.span initial={reducedMotion ? false : { opacity: 0, filter: 'blur(5px)' }} animate={{ opacity: 1, filter: 'blur(0px)' }}>{text}{suffix}</motion.span>;
}

const PROVIDER_LOGOS: Record<string, string> = {
  zhipu: assetUrl('/providers/zhipu.svg'),
  minimax: assetUrl('/providers/minimax.svg'),
  deepseek: assetUrl('/providers/deepseek.svg'),
  qwen: assetUrl('/providers/qwen.svg'),
  kimi: assetUrl('/providers/kimi.svg'),
  hunyuan: assetUrl('/providers/hunyuan.svg'),
  bytedance: assetUrl('/providers/bytedance.svg'),
  baidu: assetUrl('/providers/baidu.svg'),
  siliconflow: assetUrl('/providers/siliconflow.svg'),
  openai: assetUrl('/providers/openai.svg'),
};

// 模型名称到供应商的正则映射：自动发现的模型即使挂在自定义渠道下，也能显示对应品牌图标。
const MODEL_PROVIDER_PATTERNS: Array<[RegExp, string]> = [
  [/deepseek/i, 'deepseek'],
  [/qwen|tongyi|通义/i, 'qwen'],
  [/kimi|moonshot/i, 'kimi'],
  [/hunyuan|混元/i, 'hunyuan'],
  [/doubao|bytedance|volcengine|seed/i, 'bytedance'],
  [/ernie|baidu|qianfan|千帆/i, 'baidu'],
  [/glm|chatglm|zhipu/i, 'zhipu'],
  [/minimax|abab/i, 'minimax'],
  [/siliconflow/i, 'siliconflow'],
  [/gpt|openai|^o[134]-/i, 'openai'],
];

export function resolveProviderType(provider?: string | null, modelName?: string | null): string {
  const normalizedModel = (modelName || '').trim();
  if (normalizedModel) {
    const matched = MODEL_PROVIDER_PATTERNS.find(([pattern]) => pattern.test(normalizedModel));
    if (matched) return matched[1];
  }
  return provider || 'openai_compatible';
}

export function ProviderLogo({ provider, model, size = 20 }: { provider: string; model?: string | null; size?: number }) {
  const source = PROVIDER_LOGOS[resolveProviderType(provider, model)];
  return source
    ? <img className="provider-logo-image" src={source} alt="" width={size} height={size} />
    : <Network size={size} aria-hidden="true" />;
}

export function Spinner() {
  return <LoaderCircle className="spinner" size={24} aria-label="加载中" />;
}

export function LoadingState({ text = '正在加载…' }: { text?: string }) {
  return (
    <div className="state-box" role="status">
      <Spinner />
      <span>{text}</span>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state-box state-box-error">
      <span className="state-icon state-icon-error">
        <AlertCircle size={22} />
      </span>
      <strong>暂时无法加载</strong>
      <span className="state-description">{message}</span>
      {onRetry ? (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          <RefreshCw size={15} />
          重新加载
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({ text }: { text: string }) {
  return (
    <div className="state-box">
      <span className="state-icon">
        <Inbox size={22} />
      </span>
      <span className="state-description">{text}</span>
    </div>
  );
}

export function Card({
  title,
  subtitle,
  children,
  actions,
}: {
  title?: string;
  subtitle?: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  const reducedMotion = useReducedMotion();
  return (
    <motion.section
      className="card"
      initial={reducedMotion ? false : { opacity: 0, y: 10, scale: 0.994 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: 'spring', stiffness: 310, damping: 28 }}
    >
      {title || actions ? (
        <div className="card-heading">
          <div>
            {title ? <h2 className="card-title">{title}</h2> : null}
            {subtitle ? <p className="card-subtitle">{subtitle}</p> : null}
          </div>
          {actions ? <div className="card-actions">{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </motion.section>
  );
}

const chapters = {
  '运营总览': ['overview', ''],
  '用户管理': ['users', '工作台　/　账号管理'],
  '用户档案': ['detail', ''],
  '健康规则': ['rules', '内容管理　/　规则库'],
  '公共食谱': ['recipes', '内容管理　/　食谱库'],
  'AI 号池': ['pool', '系统管理　/　模型服务'],
  '应用更新': ['update', '系统管理　/　版本发布'],
};

export function PageHeader({ title, actions }: { title: keyof typeof chapters; actions?: ReactNode }) {
  const [art, context] = chapters[title];
  return (
    <header className="page-header">
      <div>
        <div className="page-kicker">
          {art === 'detail' ? <Link to="/users">← 返回用户列表</Link> :
            context || new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' })}
        </div>
        <h1 className="marker">{title}</h1>
      </div>
      <img className="chapter-art" src={assetUrl(`/art/${art}.webp`)} alt="" />
      {actions}
    </header>
  );
}

type ButtonProps = {
  children: ReactNode;
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost';
  size?: 'md' | 'sm';
  type?: 'button' | 'submit';
  disabled?: boolean;
  onClick?: () => void;
};

export function Button({ children, variant = 'primary', size = 'md', type = 'button', disabled, onClick }: ButtonProps) {
  return (
    <motion.button
      type={type}
      className={clsx('btn', `btn-${variant}`, size === 'sm' && 'btn-sm')}
      disabled={disabled}
      onClick={onClick}
      whileHover={disabled ? undefined : { y: -1 }}
      whileTap={disabled ? undefined : { scale: 0.98 }}
    >
      {children}
    </motion.button>
  );
}

export function RoleBadge({ roleLabels }: { roleLabels?: string[] }) {
  const labels = roleLabels && roleLabels.length > 0 ? roleLabels : ['成员'];
  return (
    <span className="badge-group">
      {labels.map((label) => {
        const badgeClass = label === '站长' ? 'badge-webmaster' : label === '管理员' ? 'badge-admin' : 'badge-member';
        return (
          <span key={label} className={clsx('badge', badgeClass)}>
            <span className="badge-text">{label}</span>
          </span>
        );
      })}
    </span>
  );
}

export function UserAvatar({
  name,
  avatarUrl,
  size = 40,
}: {
  name?: string;
  avatarUrl?: string | null;
  size?: number;
}) {
  const [previewOpen, setPreviewOpen] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const avatarStyle = { width: size, height: size };

  useEffect(() => {
    setLoadFailed(false);
    setPreviewOpen(false);
  }, [avatarUrl]);

  return (
    <>
      {avatarUrl && !loadFailed ? (
        <button
          type="button"
          className="user-avatar-button"
          style={avatarStyle}
          onClick={(event) => { event.preventDefault(); event.stopPropagation(); setPreviewOpen(true); }}
          title="点击放大头像"
        >
          <img
            src={avatarUrl}
            alt={`${name || '用户'}的头像`}
            onError={() => {
              setLoadFailed(true);
              setPreviewOpen(false);
            }}
          />
        </button>
      ) : (
        <div className="user-avatar" style={avatarStyle} aria-hidden="true">
          <img src={assetUrl('/art/doctor.png')} alt="" width={size} height={size} />
        </div>
      )}
      <Dialog open={previewOpen} title="头像预览" onClose={() => setPreviewOpen(false)}>
        <div className="avatar-preview">
          <img src={avatarUrl ?? ''} alt={`${name || '用户'}的头像`} />
        </div>
      </Dialog>
    </>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onChange: (page: number) => void;
}) {
  const totalPages = Math.max(Math.ceil(total / pageSize), 1);
  return (
    <div className="pagination">
      <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        <ChevronLeft size={15} />
        上一页
      </Button>
      <span className="pagination-info">
        <strong>{page}</strong> / {totalPages} 页 · 共 {total} 条
      </span>
      <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => onChange(page + 1)}>
        下一页
        <ChevronRight size={15} />
      </Button>
    </div>
  );
}

export function Field({
  label,
  optional,
  hint,
  children,
}: {
  label: string;
  optional?: boolean;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span className="field-label">
        {label} {optional ? <span className="optional">选填</span> : null}
      </span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

// 保留原生 dialog 的焦点管理与键盘关闭能力，视觉由统一容器负责。
export function Dialog({
  open,
  title,
  children,
  onClose,
  wide,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) {
      return;
    }
    if (open && !dialog.open) {
      dialog.showModal();
    }
    if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog ref={ref} className={clsx('dialog', wide && 'dialog-wide')} onClose={onClose}>
      <div className="dialog-body">
        <div className="dialog-heading">
          <h3>{title}</h3>
          <button type="button" className="dialog-close" aria-label="关闭对话框" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmText = '确认',
  cancelText = '取消',
  loading = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: string;
  confirmText?: string;
  cancelText?: string;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog open={open} title={title} onClose={onCancel}>
      <p>{message}</p>
      <div className="dialog-actions">
        <Button variant="ghost" disabled={loading} onClick={onCancel}>
          {cancelText}
        </Button>
        <Button variant="danger" disabled={loading} onClick={onConfirm}>
          {loading ? '处理中…' : confirmText}
        </Button>
      </div>
    </Dialog>
  );
}
