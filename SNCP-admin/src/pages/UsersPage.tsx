// 用户管理：关键字 / 角色筛选 + 分页表格

import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { fetchUsers } from '../api/admin';
import { Card, EmptyState, ErrorState, LoadingState, PageHeader, Pagination, RoleBadge, UserAvatar } from '../components/ui';
import { formatCompact, formatDateTime } from '../lib/format';

const PAGE_SIZE = 20;

export default function UsersPage() {
  const navigate = useNavigate();
  const [keyword, setKeyword] = useState('');
  const [submittedKeyword, setSubmittedKeyword] = useState('');
  const [role, setRole] = useState('');
  const [page, setPage] = useState(1);

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['users', submittedKeyword, role, page],
    queryFn: () => fetchUsers({ q: submittedKeyword || undefined, role: role || undefined, page, pageSize: PAGE_SIZE }),
  });

  const applyFilters = () => {
    setPage(1);
    setSubmittedKeyword(keyword.trim());
  };

  return (
    <>
      <PageHeader title="用户管理" />

      <div className="toolbar">
        <input
          type="text"
          placeholder="搜索昵称或手机号"
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              applyFilters();
            }
          }}
        />
        <select
          value={role}
          onChange={(event) => {
            setRole(event.target.value);
            setPage(1);
          }}
        >
          <option value="">全部角色</option>
          <option value="webmaster">站长</option>
          <option value="admin">管理员</option>
        </select>
        <button type="button" className="btn btn-primary" onClick={applyFilters}>
          查询
        </button>
        <div className="toolbar-spacer" />
        {isFetching ? <span className="pill">刷新中…</span> : data && <span>共 {data.pagination.total.toLocaleString()} 位用户</span>}
      </div>

      <Card>
        {isLoading ? (
          <LoadingState text="正在加载用户列表…" />
        ) : isError || !data ? (
          <ErrorState message={error instanceof Error ? error.message : '加载用户列表失败'} onRetry={() => void refetch()} />
        ) : data.items.length === 0 ? (
          <EmptyState text="没有符合条件的用户。" />
        ) : (
          <div className="table-wrap">
            <table className="table account-table">
              <thead>
                <tr>
                  <th className="table-index">编号</th>
                  <th>用户</th>
                  <th>角色</th>
                  <th>记餐</th>
                  <th>AI 调用</th>
                  <th>注册时间</th>
                  <th>最近活跃</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((user, index) => (
                  <tr key={user.id} className="table-row-link" onClick={(event) => {
                    if (!(event.target as HTMLElement).closest('a,button,dialog')) navigate(`/users/${user.id}`);
                  }}>
                    <td className="table-index">{(data.pagination.page - 1) * data.pagination.page_size + index + 1}</td>
                    <td>
                      <div className="user-cell">
                        <UserAvatar name={user.display_name || user.phone} avatarUrl={user.avatar_url} />
                        <Link to={`/users/${user.id}`} className="user-cell-main">
                          <div className="user-cell-name">{user.display_name || '未设置昵称'}</div>
                          <div className="user-cell-phone">{user.phone}</div>
                        </Link>
                      </div>
                    </td>
                    <td>
                      <RoleBadge roleLabels={user.role_labels} />
                    </td>
                    <td data-label="记餐">{formatCompact(user.meal_count)}</td>
                    <td data-label="AI 调用">{formatCompact(user.ai_call_count)}</td>
                    <td data-label="注册">{formatDateTime(user.created_at)}</td>
                    <td data-label="活跃">{formatDateTime(user.last_active_at)}</td>
                    <td>
                      <Link to={`/users/${user.id}`}>查看详情</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination page={data.pagination.page} pageSize={data.pagination.page_size} total={data.pagination.total} onChange={setPage} />
          </div>
        )}
      </Card>
    </>
  );
}
