// 受保护路由守卫：内存无令牌时先尝试用 HttpOnly Cookie 恢复会话，
// 恢复失败再跳转登录页；同时监听会话变化实时响应登出。

import { useEffect, useState } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { getAccessToken, refreshSession, subscribeAuth } from '../api/client';

type AuthState = 'checking' | 'authed' | 'anonymous';

export default function RequireAuth() {
  const [state, setState] = useState<AuthState>(() => (getAccessToken() ? 'authed' : 'checking'));
  const location = useLocation();

  useEffect(() => {
    let cancelled = false;
    const unsubscribe = subscribeAuth(() => {
      if (!cancelled) {
        setState(getAccessToken() ? 'authed' : 'anonymous');
      }
    });

    if (!getAccessToken()) {
      void refreshSession().then((ok) => {
        if (!cancelled && !ok) {
          setState('anonymous');
        }
      });
    }

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, []);

  if (state === 'checking') {
    return (
      <div className="boot-screen">
        <span>正在恢复后台会话…</span>
      </div>
    );
  }

  if (state === 'anonymous') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}
