// 健康规则：按禁忌标签维护禁止食材与建议

import { ShieldCheck } from 'lucide-react';
import Editor from '../components/Editor';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { deleteHealthRule, fetchHealthRules, saveHealthRule } from '../api/admin';
import { Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, LoadingState, PageHeader } from '../components/ui';
import { formatDateTime } from '../lib/format';
import { assetUrl } from '../lib/assets';
import type { HealthRule } from '../types';

type FormState = {
  tag: string;
  forbiddenText: string;
  tipsText: string;
};

const FOOD_MARKS = [
  ['花生', 'peanut'], ['奶', 'milk'], ['蛋', 'egg'], ['虾', 'shrimp'], ['小麦', 'wheat'],
];

function RuleLabel({ tag }: { tag: string }) {
  const art = FOOD_MARKS.find(([name]) => tag.includes(name))?.[1];
  return <strong>{art ? <img src={assetUrl(`/art/${art}.webp`)} alt="" /> : <ShieldCheck size={24} />}{tag}</strong>;
}

const EMPTY_FORM: FormState = { tag: '', forbiddenText: '', tipsText: '' };

function splitLines(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formToPayload(form: FormState) {
  return {
    tag: form.tag.trim(),
    forbidden_foods: splitLines(form.forbiddenText),
    tips: splitLines(form.tipsText),
  };
}

function formFromRule(rule: HealthRule): FormState {
  return {
    tag: rule.tag,
    forbiddenText: (rule.forbidden_foods || []).join('\n'),
    tipsText: (rule.tips || []).join('\n'),
  };
}

export default function HealthRulesPage() {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<HealthRule | 'new' | null>(null);
  const [deleting, setDeleting] = useState<HealthRule | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [error, setError] = useState('');

  const { data, isLoading, isError, error: queryError, refetch } = useQuery({
    queryKey: ['health-rules'],
    queryFn: fetchHealthRules,
  });

  const [query, setQuery] = useState('');
  const rules = data?.rules.filter(rule =>
    [rule.tag, ...(rule.forbidden_foods || [])].some(value => value.includes(query.trim()))) ?? [];

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['health-rules'] });
  };

  const saveMutation = useMutation({
    mutationFn: saveHealthRule,
    onSuccess: () => {
      setEditing(null);
      setError('');
      invalidate();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : '保存失败');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (ruleId: number) => deleteHealthRule(ruleId),
    onSuccess: () => {
      if (editing && editing !== 'new' && editing.id === deleting?.id) setEditing(null);
      setDeleting(null);
      invalidate();
    },
    onError: (err) => {
      setDeleting(null);
      setError(err instanceof Error ? err.message : '删除失败');
    },
  });

  const openCreate = () => {
    setForm(EMPTY_FORM);
    setError('');
    setEditing('new');
  };

  const openEdit = (rule: HealthRule) => {
    setForm(formFromRule(rule));
    setError('');
    setEditing(rule);
  };

  const handleSave = (event: FormEvent) => {
    event.preventDefault();
    if (!form.tag.trim()) {
      setError('请填写标签');
      return;
    }
    setError('');
    saveMutation.mutate(formToPayload(form));
  };

  return (
    <>
      <PageHeader title="健康规则" actions={<Button onClick={openCreate} disabled={saveMutation.isPending}>＋ 新增规则</Button>} />

      {error && !editing ? <div className="error-banner">{error}</div> : null}
      <div className={editing ? 'workbench editing' : 'workbench'}>
        <div className="catalog">

          <div className="toolbar">
            <input type="search" placeholder="搜索标签或食材" value={query} onChange={event => setQuery(event.target.value)} />
            <span>共 {rules.length} 条规则</span>
          </div>
          <Card>
            {isLoading ? (
              <LoadingState text="正在加载健康规则…" />
            ) : isError || !data ? (
              <ErrorState message={queryError instanceof Error ? queryError.message : '加载健康规则失败'} onRetry={() => void refetch()} />
            ) : !rules.length ? (
              <EmptyState text="暂无匹配规则。" />
            ) : (
              <div className="rule-list">
                <div><span>标签</span><span>禁忌食材与建议</span><span>更新时间</span></div>
                {rules.map(rule => (
                  <button key={rule.id} disabled={saveMutation.isPending} onClick={() => openEdit(rule)}
                    aria-pressed={!!editing && editing !== 'new' && editing.id === rule.id}>
                    <RuleLabel tag={rule.tag} />
                    <span>{rule.forbidden_foods?.join('、') || '暂无'}<small>{rule.tips?.join('。')}</small></span>
                    <span>{formatDateTime(rule.updated_at)}</span>
                  </button>
                ))}
              </div>
            )}
          </Card>

        </div>
        <Editor
          item={editing === 'new' ? 'new' : editing?.id ?? null}
          title={editing === 'new' ? '新增健康规则' : `编辑规则：${editing ? editing.tag : ''}`}
          onClose={() => setEditing(null)}
        >
          <form onSubmit={(e) => void handleSave(e)}>
            <Field label="标签" hint="保存同名标签会覆盖原规则。">
              <input
                type="text"
                value={form.tag}
                placeholder="例如：糖尿病"
                onChange={(event) => setForm((current) => ({ ...current, tag: event.target.value }))}
              />
            </Field>
            <Field label="禁忌食材" hint="每行一项。">
              <textarea
                value={form.forbiddenText}
                placeholder={'白糖\n蜂蜜\n含糖饮料'}
                onChange={(event) => setForm((current) => ({ ...current, forbiddenText: event.target.value }))}
              />
            </Field>
            <Field label="建议" optional hint="每行一项。">
              <textarea
                value={form.tipsText}
                placeholder={'选择无糖替代品\n控制每日主食摄入量'}
                onChange={(event) => setForm((current) => ({ ...current, tipsText: event.target.value }))}
              />
            </Field>
            {error && <div className="error-banner" role="alert">{error}</div>}
            <div className="dialog-actions">
              {editing && editing !== 'new' && <Button variant="danger" disabled={saveMutation.isPending} onClick={() => setDeleting(editing)}>删除</Button>}
              <Button variant="ghost" onClick={() => setEditing(null)} disabled={saveMutation.isPending}>
                取消
              </Button>
              <Button type="submit" disabled={saveMutation.isPending}>
                {saveMutation.isPending ? '保存中…' : '保存'}
              </Button>
            </div>
          </form>
        </Editor>
      </div>

      <ConfirmDialog
        open={deleting !== null}
        title="删除健康规则"
        message={`确认删除规则「${deleting ? deleting.tag : ''}」？该操作不可恢复。`}
        confirmText="删除"
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (deleting) {
            deleteMutation.mutate(deleting.id);
          }
        }}
        onCancel={() => setDeleting(null)}
      />
    </>
  );
}
