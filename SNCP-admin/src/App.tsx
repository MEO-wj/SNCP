import { Navigate, Route, Routes } from 'react-router-dom';
import AppShell from './components/AppShell';
import RequireAuth from './components/RequireAuth';
import AppUpdatePage from './pages/AppUpdatePage';
import HealthRulesPage from './pages/HealthRulesPage';
import LoginPage from './pages/LoginPage';
import OverviewPage from './pages/OverviewPage';
import RecipesPage from './pages/RecipesPage';
import UserDetailPage from './pages/UserDetailPage';
import UsersPage from './pages/UsersPage';
import AiPoolPage from './pages/AiPoolPage';

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          <Route index element={<OverviewPage />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="/users/:userId" element={<UserDetailPage />} />
          <Route path="/health-rules" element={<HealthRulesPage />} />
          <Route path="/recipes" element={<RecipesPage />} />
          <Route path="/ai-pool" element={<AiPoolPage />} />
          <Route path="/app-update" element={<AppUpdatePage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
