// 管理员登录页：账号密码 + 会话建立后跳转来源页

import { ArrowRight, Eye, EyeOff, HeartPulse, LockKeyhole, ShieldCheck, Sparkles, UserRound } from 'lucide-react';
import { motion } from 'motion/react';
import { useState, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { login } from '../api/auth';
import { setSession } from '../api/client';
import { Button, Field } from '../components/ui';

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? '/';

  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      const result = await login(identifier.trim(), password);
      setSession(result.access_token, result.user);
      navigate(from, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败，请稍后重试');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-shell">
        <motion.section
          className="login-intro"
          initial={{ opacity: 0, x: -12 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.35, ease: 'easeOut' }}
        >
          <div className="login-brand">
            <span className="login-brand-mark">
              <HeartPulse size={22} strokeWidth={2.3} />
            </span>
            <span>
              <strong>SNCP</strong>
              <small>营养健康管理</small>
            </span>
          </div>
          <div className="login-intro-copy">
            <span className="login-kicker">运营管理中心</span>
            <h1>让健康服务的每一次运行，都清晰可见。</h1>
            <p>统一管理用户、健康规则、公共食谱与 AI 资源，为 SNCP 客户端提供稳定可靠的运营支持。</p>
          </div>
          <div className="login-feature-grid">
            <div className="login-feature">
              <span><ShieldCheck size={18} /></span>
              <div>
                <strong>安全访问</strong>
                <small>独立管理员会话</small>
              </div>
            </div>
            <div className="login-feature">
              <span><Sparkles size={18} /></span>
              <div>
                <strong>资源洞察</strong>
                <small>AI 用量集中巡检</small>
              </div>
            </div>
          </div>
          <div className="login-orbit" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
        </motion.section>

        <motion.section
          className="login-card"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.32, delay: 0.08, ease: 'easeOut' }}
        >
          <div className="login-card-heading">
            <span className="login-security-icon"><LockKeyhole size={19} /></span>
            <div>
              <h2>欢迎回来</h2>
              <p className="login-sub">请使用内部管理员账号继续</p>
            </div>
          </div>

          {error ? (
            <div className="error-banner login-error" role="alert">
              {error}
            </div>
          ) : null}

          <form onSubmit={(event) => void handleSubmit(event)}>
            <Field label="账号 / 手机号">
              <div className="input-with-icon">
                <UserRound size={17} />
                <input
                  type="text"
                  value={identifier}
                  autoComplete="username"
                  placeholder="请输入管理员账号或手机号"
                  onChange={(event) => setIdentifier(event.target.value)}
                  disabled={submitting}
                  autoFocus
                />
              </div>
            </Field>
            <Field label="密码">
              <div className="input-with-icon input-with-action">
                <LockKeyhole size={17} />
                <input
                  type={passwordVisible ? 'text' : 'password'}
                  value={password}
                  autoComplete="current-password"
                  placeholder="请输入登录密码"
                  onChange={(event) => setPassword(event.target.value)}
                  disabled={submitting}
                />
                <button
                  type="button"
                  className="input-action"
                  aria-label={passwordVisible ? '隐藏密码' : '显示密码'}
                  onClick={() => setPasswordVisible((value) => !value)}
                >
                  {passwordVisible ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </Field>
            <Button type="submit" disabled={submitting || !identifier.trim() || !password}>
              {submitting ? '正在验证…' : '进入管理后台'}
              {!submitting ? <ArrowRight size={17} /> : null}
            </Button>
          </form>
          <p className="login-notice">
            <ShieldCheck size={14} />
            仅限授权人员访问，操作会受到权限策略保护
          </p>
        </motion.section>
      </div>
    </div>
  );
}
