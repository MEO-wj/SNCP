// 后台应用外壳：提供统一导航、页面上下文和移动端访问体验

import { useState, useEffect, useSyncExternalStore, type ComponentType } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  ShieldCheck,
  ChartNoAxesColumnIncreasing,
  LogOut,
  Menu,
  CloudUpload,
  ChefHat,
  Users,
  Bot,
  X,
  type LucideProps,
} from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { AnimatePresence, motion } from 'motion/react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { getSessionUser, clearSession, subscribeAuth } from '../api/client';
import { logout } from '../api/auth';
import { ConfirmDialog, RoleBadge, UserAvatar } from './ui';
import { assetUrl } from '../lib/assets';

type NavItem = {
  to: string;
  label: string;
  icon: ComponentType<LucideProps>;
};

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: '运营总览', icon: ChartNoAxesColumnIncreasing },
  { to: '/users', label: '用户管理', icon: Users },
  { to: '/health-rules', label: '健康规则', icon: ShieldCheck },
  { to: '/recipes', label: '公共食谱', icon: ChefHat },
  { to: '/ai-pool', label: 'AI 号池', icon: Bot },
  { to: '/app-update', label: '应用更新', icon: CloudUpload },
];

function getCurrentNav(pathname: string) {
  if (pathname.startsWith('/users')) {
    return NAV_ITEMS[1];
  }
  return NAV_ITEMS.find((item) => item.to === pathname) ?? NAV_ITEMS[0];
}

export default function AppShell() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const location = useLocation();
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const user = useSyncExternalStore(subscribeAuth, getSessionUser);
  useEffect(() => {
    window.scrollTo(0, 0);
    setMobileNavOpen(false);
  }, [location.pathname]);
  const currentNav = getCurrentNav(location.pathname);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const dismiss = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('dialog[open]')) setMobileNavOpen(false);
    };
    window.addEventListener('keydown', dismiss);
    return () => window.removeEventListener('keydown', dismiss);
  }, [mobileNavOpen]);

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await logout();
    } catch {
      // 服务端不可达时仍清理本地会话，避免用户被困在失效状态。
    } finally {
      clearSession();
      queryClient.clear();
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
          <img className="sidebar-brand-icon" src={assetUrl('/art/app-icon.png')} alt="拧心食伴" />
          <div className="sidebar-brand-copy">
            <div className="sidebar-brand-name">拧心食伴</div>
            <div className="sidebar-brand-sub">管理后台</div>
          </div>
          <button type="button" className="sidebar-mobile-close" aria-label="关闭导航" onClick={closeMobileNav}>
            <X size={19} />
          </button>
        </div>


        <nav className="sidebar-nav" aria-label="后台主导航">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                aria-label={item.label}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
                onClick={closeMobileNav}
              >
                {({ isActive }) => (
                  <>
                    {isActive ? <motion.span className="nav-active-marker" layoutId="nav-active-marker" transition={{ type: "spring", stiffness: 390, damping: 33 }} /> : null}
                    <span className="nav-link-icon">
                      <Icon size={23} strokeWidth={1.8} />
                    </span>
                    <span className="nav-link-copy">
                      <span className="nav-link-label">{item.label}</span>
                    </span>
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-footer-user">
            <UserAvatar name={user?.display_name} avatarUrl={user?.avatar_url} size={38} />
            <div className="sidebar-footer-copy">
              <strong>{user?.display_name || '管理员'}</strong>
              <RoleBadge roleLabels={user?.role_labels} />
            </div>
          </div>
          <button type="button" aria-label="退出登录" className="logout" onClick={() => setConfirmLogout(true)}>
            <LogOut size={20} />
          </button>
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
          <button type="button" className="mobile-menu-button" aria-label="打开导航" onClick={() => setMobileNavOpen(true)}>
            <Menu size={21} />
          </button>
          <strong>{currentNav.label}</strong>
          <UserAvatar name={user?.display_name} avatarUrl={user?.avatar_url} size={34} />
        </header>

        <motion.main
          key={location.pathname}
          className="content"
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.29, ease: [0.2, 0.8, 0.25, 1] }}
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
