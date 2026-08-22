// 用户详情：集中呈现身份、活跃概况、健康档案与营养目标

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  ArrowLeft,
  Beef,
  CalendarDays,
  Candy,
  Clock3,
  Droplets,
  Flame,
  HeartPulse,
  IdCard,
  Phone,
  Ruler,
  Salad,
  ShieldAlert,
  Sparkles,
  Utensils,
  Weight,
  Wheat,
  type LucideIcon,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { fetchUserDetail, promoteAdmin, revokeAdmin } from '../api/admin';
import {
  AnimatedNumber,
  Button,
  Card,
  ConfirmDialog,
  ErrorState,
  LoadingState,
  PageHeader,
  RoleBadge,
  UserAvatar,
} from '../components/ui';
import { formatDateTime } from '../lib/format';
import type { HealthProfile, NutritionGoals } from '../types';

type DetailItem = {
  label: string;
  value: string;
  icon: LucideIcon;
  tone?: 'orange' | 'blue' | 'green' | 'rose';
};

function DetailList({ items }: { items: DetailItem[] }) {
  return (
    <div className="user-detail-list">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <div key={item.label} className="user-detail-row">
            <span className={`user-detail-row-icon is-${item.tone || 'orange'}`}>
              <Icon size={17} aria-hidden="true" />
            </span>
            <div className="user-detail-row-copy">
              <span>{item.label}</span>
              <strong className={item.value === '未填写' || item.value === '未设置' || item.value === '暂无' ? 'is-empty' : undefined}>
                {item.value}
              </strong>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function SummaryItem({ icon: Icon, label, value, hint, tone = 'orange' }: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  hint: string;
  tone?: 'orange' | 'blue' | 'green' | 'rose';
}) {
  return (
    <div className="user-summary-item">
      <span className={`user-summary-icon is-${tone}`}><Icon size={18} aria-hidden="true" /></span>
      <div>
        <span className="user-summary-label">{label}</span>
        <strong className="user-summary-value">{value}</strong>
        <span className="user-summary-hint">{hint}</span>
      </div>
    </div>
  );
}

function joinList(values?: string[]): string {
  const list = (values || []).filter(Boolean);
  return list.length > 0 ? list.join('、') : '暂无';
}

function profileItems(profile: HealthProfile): DetailItem[] {
  const genderText = profile.gender === 'male' ? '男' : profile.gender === 'female' ? '女' : profile.gender || '未填写';
  return [
    { label: '性别', value: genderText, icon: IdCard },
    { label: '出生年份', value: profile.birth_year ? String(profile.birth_year) : '未填写', icon: CalendarDays },
    { label: '身高', value: profile.height_cm ? `${profile.height_cm} cm` : '未填写', icon: Ruler, tone: 'blue' },
    { label: '体重', value: profile.weight_kg ? `${profile.weight_kg} kg` : '未填写', icon: Weight, tone: 'blue' },
    { label: '慢性病', value: joinList(profile.chronic_conditions), icon: HeartPulse, tone: 'rose' },
    { label: '过敏原', value: joinList(profile.allergies), icon: ShieldAlert, tone: 'rose' },
    { label: '口味偏好', value: joinList(profile.taste_preferences), icon: Salad, tone: 'green' },
  ];
}

function goalItems(goals: NutritionGoals): DetailItem[] {
  const range = (min?: number | null, max?: number | null, unit = '') => {
    if (min == null && max == null) return '未设置';
    if (min != null && max != null) return `${min}–${max} ${unit}`.trim();
    return `${min ?? max} ${unit}${min == null ? '以内' : '以上'}`.trim();
  };
  return [
    { label: '每日热量', value: range(goals.calories_min, goals.calories_max, 'kcal'), icon: Flame },
    { label: '蛋白质', value: range(goals.protein_min, goals.protein_max, 'g'), icon: Beef, tone: 'rose' },
    { label: '脂肪', value: range(goals.fat_min, goals.fat_max, 'g'), icon: Droplets, tone: 'blue' },
    { label: '碳水化合物', value: range(goals.carbs_min, goals.carbs_max, 'g'), icon: Wheat },
    { label: '钠摄入上限', value: goals.sodium_max != null ? `${goals.sodium_max} mg 以内` : '未设置', icon: Activity, tone: 'blue' },
    { label: '糖摄入上限', value: goals.sugar_max != null ? `${goals.sugar_max} g 以内` : '未设置', icon: Candy, tone: 'rose' },
  ];
}

export default function UserDetailPage() {
  const { userId = '' } = useParams();
  const queryClient = useQueryClient();
  const [confirmAction, setConfirmAction] = useState<'promote' | 'revoke' | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['user-detail', userId],
    queryFn: () => fetchUserDetail(userId),
    enabled: Boolean(userId),
  });

  const roleMutation = useMutation({
    mutationFn: (action: 'promote' | 'revoke') =>
      action === 'promote' ? promoteAdmin(userId) : revokeAdmin(userId),
    onSuccess: () => {
      setConfirmAction(null);
      void queryClient.invalidateQueries({ queryKey: ['user-detail', userId] });
      void queryClient.invalidateQueries({ queryKey: ['users'] });
      void queryClient.invalidateQueries({ queryKey: ['overview'] });
    },
  });

  if (isLoading) return <LoadingState text="正在加载用户详情…" />;
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : '加载用户详情失败'} onRetry={() => void refetch()} />;
  }

  const { user, profile, goals, permissions } = data;
  const isAdmin = (user.roles || []).includes('admin') || (user.roles || []).includes('webmaster');
  const displayName = user.display_name || user.phone || '未命名用户';
  const mutationError = roleMutation.isError
    ? roleMutation.error instanceof Error ? roleMutation.error.message : '操作失败'
    : null;

  return (
    <>
      <div className="user-detail-page-header">
        <PageHeader title="用户档案" subtitle="查看账号状态、使用概况与个性化健康配置。" />
        <Link className="user-back-link" to="/users"><ArrowLeft size={16} /> 返回用户列表</Link>
      </div>

      {mutationError ? <div className="error-banner">{mutationError}</div> : null}

      <Card>
        <div className="user-profile-hero">
          <div className="user-profile-identity">
            <div className="user-profile-avatar-wrap">
              <UserAvatar name={displayName} avatarUrl={user.avatar_url} size={82} />
              <span className="user-profile-presence" title="账号正常" />
            </div>
            <div className="user-profile-heading">
              <div className="user-profile-name-row">
                <h2>{displayName}</h2>
                <RoleBadge roleLabels={user.role_labels} />
              </div>
              <div className="user-profile-contact">
                <span><Phone size={15} />{user.phone || '未绑定手机号'}</span>
                <span><IdCard size={15} />编号 {user.id}</span>
              </div>
              <p>注册于 {formatDateTime(user.created_at)}，最近活跃于 {formatDateTime(user.last_active_at)}</p>
            </div>
          </div>

          {permissions.viewer_can_manage_roles ? (
            <div className="user-profile-actions">
              {permissions.can_promote_to_admin ? (
                <Button variant="secondary" onClick={() => setConfirmAction('promote')}>设为管理员</Button>
              ) : null}
              {permissions.can_revoke_admin ? (
                <Button variant="danger" onClick={() => setConfirmAction('revoke')}>撤销管理员</Button>
              ) : null}
              {!isAdmin ? <span className="user-account-state"><span />普通成员</span> : null}
            </div>
          ) : null}
        </div>

        <div className="user-summary-grid">
          <SummaryItem icon={Utensils} label="记餐次数" value={<AnimatedNumber value={user.meal_count} />} hint="累计营养记录" />
          <SummaryItem icon={Sparkles} label="AI 调用" value={<AnimatedNumber value={user.ai_call_count} />} hint="累计智能服务" tone="blue" />
          <SummaryItem icon={Clock3} label="最近登录" value={formatDateTime(user.last_login_at)} hint="账号登录时间" tone="green" />
          <SummaryItem icon={Activity} label="最近活跃" value={formatDateTime(user.last_active_at)} hint="应用内最后活动" tone="rose" />
        </div>
      </Card>

      <div className="user-profile-sections">
        <Card title="健康档案" subtitle="用户填写的身体状况与饮食偏好，用于营养分析。">
          <DetailList items={profileItems(profile)} />
        </Card>
        <Card title="每日营养目标" subtitle="用户设定的每日营养摄入范围与上限。">
          <DetailList items={goalItems(goals)} />
        </Card>
      </div>

      <ConfirmDialog
        open={confirmAction === 'promote'}
        title="设为管理员"
        message={`确认将 ${displayName} 设为管理员？该账号将能访问管理后台全部数据。`}
        confirmText="确认设置"
        loading={roleMutation.isPending}
        onConfirm={() => roleMutation.mutate('promote')}
        onCancel={() => setConfirmAction(null)}
      />
      <ConfirmDialog
        open={confirmAction === 'revoke'}
        title="撤销管理员"
        message={`确认撤销 ${displayName} 的管理员权限？撤销后该账号将无法访问管理后台。`}
        confirmText="确认撤销"
        loading={roleMutation.isPending}
        onConfirm={() => roleMutation.mutate('revoke')}
        onCancel={() => setConfirmAction(null)}
      />
    </>
  );
}
