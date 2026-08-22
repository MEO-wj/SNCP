// 后台应用外壳：提供统一导航、页面上下文和移动端访问体验

import { useState, type ComponentType } from 'react';
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  HeartPulse,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  Smartphone,
  UtensilsCrossed,
  Users,
  Network,
  X,
  type LucideProps,
} from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { getSessionUser, setSession } from '../api/client';
import { logout } from '../api/auth';
import { ConfirmDialog, UserAvatar } from './ui';

type NavItem = {
  to: string;
  label: string;
  description: string;
  icon: ComponentType<LucideProps>;
};

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: '运营总览', description: '关键指标与资源用量', icon: LayoutDashboard },
  { to: '/users', label: '用户管理', description: '账号、角色与活跃数据', icon: Users },
  { to: '/health-rules', label: '健康规则', description: '饮食禁忌与健康提示', icon: HeartPulse },
  { to: '/recipes', label: '公共食谱', description: '公共内容与食材配置', icon: UtensilsCrossed },
  { to: '/ai-pool', label: 'AI 号池', description: '渠道、模型与故障切换', icon: Network },
  { to: '/app-update', label: '应用更新', description: '版本发布与升级策略', icon: Smartphone },
];

function getCurrentNav(pathname: string) {
  if (pathname.startsWith('/users')) {
    return NAV_ITEMS[1];
  }
  return NAV_ITEMS.find((item) => item.to === pathname) ?? NAV_ITEMS[0];
}

export default function AppShell() {
  const navigate = useNavigate();
  const location = useLocation();
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const user = getSessionUser();
  const currentNav = getCurrentNav(location.pathname);

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // 服务端不可达时仍清理本地会话，避免用户被困在失效状态。
    } finally {
      setSession(null);
      setLoggingOut(false);
      setConfirmLogout(false);
      navigate('/login', { replace: true });
    }
  };

  const closeMobileNav = () => setMobileNavOpen(false);

  return (
    <div className={`app-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <AnimatePresence>
        {mobileNavOpen ? (
          <motion.button
            type="button"
            className="sidebar-backdrop"
            aria-label="关闭导航"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={closeMobileNav}
          />
        ) : null}
      </AnimatePresence>

      <aside className={`sidebar${mobileNavOpen ? ' mobile-open' : ''}`}>
        <div className="sidebar-brand">
          <div className="sidebar-brand-logo" aria-hidden="true">
            <Activity size={20} strokeWidth={2.4} />
          </div>
          <div className="sidebar-brand-copy">
            <div className="sidebar-brand-name">SNCP</div>
            <div className="sidebar-brand-sub">营养健康运营台</div>
          </div>
          <button type="button" className="sidebar-mobile-close" aria-label="关闭导航" onClick={closeMobileNav}>
            <X size={19} />
          </button>
        </div>

        <div className="sidebar-section">工作台</div>
        <nav className="sidebar-nav" aria-label="后台主导航">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                title={sidebarCollapsed ? item.label : undefined}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
                onClick={closeMobileNav}
              >
                {({ isActive }) => (
                  <>
                    {isActive ? <motion.span className="nav-active-marker" layoutId="nav-active-marker" /> : null}
                    <span className="nav-link-icon">
                      <Icon size={19} strokeWidth={isActive ? 2.25 : 1.9} />
                    </span>
                    <span className="nav-link-copy">
                      <span className="nav-link-label">{item.label}</span>
                      <span className="nav-link-description">{item.description}</span>
                    </span>
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="system-status" title="后台服务状态">
            <span className="system-status-dot" />
            <span className="sidebar-footer-copy">
              <strong>管理服务</strong>
              <span>安全会话已连接</span>
            </span>
          </div>
          <button
            type="button"
            className="sidebar-collapse"
            aria-label={sidebarCollapsed ? '展开侧栏' : '收起侧栏'}
            onClick={() => setSidebarCollapsed((value) => !value)}
          >
            {sidebarCollapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-context">
            <button type="button" className="mobile-menu-button" aria-label="打开导航" onClick={() => setMobileNavOpen(true)}>
              <Menu size={20} />
            </button>
            <div>
              <div className="topbar-eyebrow">SNCP 运营管理</div>
              <div className="topbar-title">{currentNav.label}</div>
            </div>
          </div>
          <div className="topbar-actions">
            <div className="topbar-user">
              <UserAvatar name={user?.display_name || '管理员'} avatarUrl={user?.avatar_url} size={34} />
              <div className="topbar-user-meta">
                <div className="topbar-user-name">{user?.display_name || '管理员'}</div>
                <div className="topbar-user-roles">
                  <ShieldCheck size={12} />
                  {(user?.role_labels || ['成员']).join(' / ')}
                </div>
              </div>
            </div>
            <button type="button" className="btn btn-secondary btn-sm topbar-logout" onClick={() => setConfirmLogout(true)}>
              <LogOut size={15} />
              <span>退出</span>
            </button>
          </div>
        </header>

        <motion.main
          key={location.pathname}
          className="content"
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.22, ease: 'easeOut' }}
        >
          <Outlet />
        </motion.main>
      </div>

      <ConfirmDialog
        open={confirmLogout}
        title="退出登录"
        message="确认退出当前后台会话吗？下次进入需要重新登录。"
        confirmText="退出"
        loading={loggingOut}
        onConfirm={() => void handleLogout()}
        onCancel={() => setConfirmLogout(false)}
      />
    </div>
  );
}
