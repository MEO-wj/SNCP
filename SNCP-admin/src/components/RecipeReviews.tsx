import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Pencil, X } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { decideRecipeReviews, fetchRecipeReviews } from '../api/admin';
import type { RecipeReview } from '../types';
import { Button, Card, ConfirmDialog, EmptyState, ErrorState, LoadingState, Pagination } from './ui';
import RecipeCover from './RecipeCover';

const PAGE_SIZE = 10;
type Decision = { action: 'approve' | 'reject'; ids: number[]; name?: string };

export default function RecipeReviews({ children, editing, onEdit }: {
  children: ReactNode;
  editing: boolean;
  onEdit: (recipe: RecipeReview) => void;
}) {
  const client = useQueryClient();
  const [pending, setPending] = useState(false);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number[]>([]);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [feedback, setFeedback] = useState('');
  const decide = useMutation({
    mutationFn: ({ action, ids }: Decision) => decideRecipeReviews({ action, ids }),
    onSuccess: ({ count }, { action }) => {
      setFeedback(`已${action === 'approve' ? '通过' : '驳回'} ${count} 道食谱`);
      if (action === 'approve') void client.invalidateQueries({ queryKey: ['server-recipes'] });
    },
    onSettled: () => {
      setSelected([]);
      setDecision(null);
      void client.invalidateQueries({ queryKey: ['recipe-reviews'] });
    },
  });
  // 待审核封面随列表返回，只在查看时加载整页，选择期间保持当前页稳定。
  const limit = pending ? PAGE_SIZE : 0;
  const reviews = useQuery({
    queryKey: ['recipe-reviews', page, limit],
    queryFn: () => fetchRecipeReviews((page - 1) * limit, limit),
    enabled: !editing && !selected.length && !decision,
    refetchInterval: 30000,
    gcTime: 0,
  });
  const items = reviews.data?.items ?? [];
  const total = reviews.data?.total;
  const ids = items.map(item => item.review_id);
  const checked = selected.filter(id => ids.includes(id));
  const busy = editing || decide.isPending;
  const changePage = (next: number) => {
    setSelected([]);
    setPage(next);
  };
  useEffect(() => {
    if (total != null && page > 1 && (page - 1) * PAGE_SIZE >= total) {
      setPage(Math.max(1, Math.ceil(total / PAGE_SIZE)));
    }
  }, [total, page]);

  const switchView = (review: boolean) => {
    changePage(1);
    setPending(review);
    setFeedback('');
    decide.reset();
  };
  const ask = (action: Decision['action'], item?: RecipeReview) => {
    setFeedback('');
    setDecision({ action, ids: item ? [item.review_id] : checked, name: item?.name });
  };
  const approving = decision?.action === 'approve';
  const subject = decision?.name ? `「${decision.name}」` : `所选的 ${decision?.ids.length} 道食谱`;
  return (
    <>
      <div className="review-toolbar">
        <div className="review-tabs">
          <button type="button" disabled={busy} aria-pressed={!pending} onClick={() => switchView(false)}>正式食谱</button>
          <button type="button" disabled={busy} aria-pressed={pending} onClick={() => switchView(true)}>
            待审核 {total != null && <span>{total}</span>}
          </button>
        </div>
        {pending && !!ids.length && <div className="review-actions">
          {!!checked.length && <span>已选 {checked.length} 道</span>}
          <Button variant="secondary" size="sm" disabled={busy || !checked.length} onClick={() => ask('approve')}>
            <Check size={15} />批量通过
          </Button>
          <Button variant="danger" size="sm" disabled={busy || !checked.length} onClick={() => ask('reject')}>
            <X size={15} />批量驳回
          </Button>
        </div>}
      </div>
      {!pending ? children : <Card>
        {decide.error && <div className="error-banner" role="alert">{decide.error.message}</div>}
        {feedback && <div className="success-banner" role="status">{feedback}</div>}
        {reviews.isError ? <ErrorState message={reviews.error.message} onRetry={() => void reviews.refetch()} />
          : !reviews.data ? <LoadingState text="正在加载待审核食谱…" />
          : !items.length ? <EmptyState text="暂无待审核食谱。" />
          : <>
            <div className="table-wrap">
              <table className="table review-list">
                <thead>
                  <tr>
                    <th><input type="checkbox" aria-label="全选本页" disabled={busy}
                      checked={checked.length === ids.length} onChange={event => setSelected(event.target.checked ? ids : [])} /></th>
                    <th>封面</th><th>菜名</th><th>来源</th><th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map(item => (
                    <tr key={item.review_id}>
                      <td><input type="checkbox" aria-label={`选择${item.name}`} disabled={busy}
                        checked={checked.includes(item.review_id)} onChange={event => setSelected(event.target.checked
                          ? [...checked, item.review_id] : checked.filter(id => id !== item.review_id))} /></td>
                      <td><RecipeCover url={item.cover_url} /></td>
                      <td><strong>{item.name}</strong><small>{item.cuisine}</small></td>
                      <td>{item.source_provider || 'Cook1Cook'}</td>
                      <td><div className="review-actions">
                        <Button variant="secondary" size="sm" disabled={busy} onClick={() => { setSelected([]); onEdit(item); }}>
                          <Pencil size={14} />查看与编辑
                        </Button>
                        <Button variant="secondary" size="sm" disabled={busy} onClick={() => ask('approve', item)}>
                          <Check size={15} />通过
                        </Button>
                        <Button variant="danger" size="sm" disabled={busy} onClick={() => ask('reject', item)}>
                          <X size={15} />驳回
                        </Button>
                      </div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {reviews.data.total > PAGE_SIZE && <Pagination page={page} pageSize={PAGE_SIZE} total={reviews.data.total}
              onChange={next => { if (!busy) changePage(next); }} />}
          </>}
      </Card>}
      <ConfirmDialog open={!!decision} title={approving ? '通过审核' : '驳回食谱'}
        message={approving ? `确认将${subject}加入正式食谱库？通过后所有用户都可以查看。` : `确认驳回${subject}？驳回后将从待审核列表中移除。`}
        confirmText={approving ? '确认通过' : '确认驳回'} loading={decide.isPending}
        onConfirm={() => decision && decide.mutate(decision)} onCancel={() => setDecision(null)} />
    </>
  );
}
