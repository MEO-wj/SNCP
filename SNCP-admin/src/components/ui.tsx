// 基础 UI 组件：统一反馈、内容容器、表单与对话框行为

import { clsx } from 'clsx';
import { AlertCircle, ChevronLeft, ChevronRight, Inbox, LoaderCircle, Network, RefreshCw, X } from 'lucide-react';
import { animate, motion, useMotionValue, useMotionValueEvent, useReducedMotion } from 'motion/react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { updateCardSpotlight } from '../lib/motion';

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
  const [display, setDisplay] = useState(value ?? 0);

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
  zhipu: '/providers/zhipu.svg',
  minimax: '/providers/minimax.svg',
  deepseek: '/providers/deepseek.svg',
  openai: '/providers/openai.svg',
};

export function ProviderLogo({ provider, size = 20 }: { provider: string; size?: number }) {
  const source = PROVIDER_LOGOS[provider];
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
      className="card fx-card"
      initial={reducedMotion ? false : { opacity: 0, y: 10, scale: 0.994 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      whileHover={reducedMotion ? undefined : { y: -3, scale: 1.002 }}
      transition={{ type: 'spring', stiffness: 310, damping: 28 }}
      onPointerMove={updateCardSpotlight}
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

export function PageHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <motion.header className="page-header" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.32 }}>
      <div>
        <span className="page-kicker">控制中心</span>
        <h1>{title}</h1>
        {subtitle ? <p>{subtitle}</p> : null}
      </div>
    </motion.header>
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
            {label}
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
  const text = (name || 'U').slice(0, 1).toUpperCase();
  const avatarStyle = { width: size, height: size };

  useEffect(() => {
    setLoadFailed(false);
  }, [avatarUrl]);

  return (
    <>
      {avatarUrl && !loadFailed ? (
        <button
          type="button"
          className="user-avatar-button"
          style={avatarStyle}
          onClick={() => setPreviewOpen(true)}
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
          {text}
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
