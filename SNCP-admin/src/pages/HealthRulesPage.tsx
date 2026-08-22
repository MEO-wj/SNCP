// 健康规则：按禁忌标签维护禁止食材与建议

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { deleteHealthRule, fetchHealthRules, saveHealthRule } from '../api/admin';
import { Button, Card, ConfirmDialog, Dialog, EmptyState, ErrorState, Field, LoadingState, PageHeader } from '../components/ui';
import { formatDateTime } from '../lib/format';
import type { HealthRule } from '../types';

type FormState = {
  tag: string;
  forbiddenText: string;
  tipsText: string;
};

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
      setDeleting(null);
      invalidate();
    },
    onError: (err) => {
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
      setError('请填写标签（tag）');
      return;
    }
    setError('');
    saveMutation.mutate(formToPayload(form));
  };

  return (
    <>
      <PageHeader title="健康规则" subtitle="按标签维护用户的禁忌食材与营养建议，推荐与分析时会参考这些规则。" />

      {error ? <div className="error-banner">{error}</div> : null}

      <Card
        title="规则列表"
        actions={
          <Button onClick={openCreate}>新增规则</Button>
        }
      >
        {isLoading ? (
          <LoadingState text="正在加载健康规则…" />
        ) : isError || !data ? (
          <ErrorState message={queryError instanceof Error ? queryError.message : '加载健康规则失败'} onRetry={() => void refetch()} />
        ) : data.rules.length === 0 ? (
          <EmptyState text="暂无健康规则，点击右上角新增。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>标签</th>
                  <th>禁忌食材</th>
                  <th>建议</th>
                  <th>更新时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {data.rules.map((rule) => (
                  <tr key={rule.id}>
                    <td>
                      <span className="badge badge-webmaster">{rule.tag}</span>
                    </td>
                    <td>
                      <div className="tag-list">
                        {(rule.forbidden_foods || []).map((item) => (
                          <span key={item} className="pill">
                            {item}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      {(rule.tips || []).map((tip, index) => (
                        <div key={`${rule.id}-tip-${index}`} style={{ fontSize: 13 }}>
                          · {tip}
                        </div>
                      ))}
                    </td>
                    <td>{formatDateTime(rule.updated_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 8 }}>
                        <Button variant="secondary" size="sm" onClick={() => openEdit(rule)}>
                          编辑
                        </Button>
                        <Button variant="danger" size="sm" onClick={() => setDeleting(rule)}>
                          删除
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Dialog
        open={editing !== null}
        title={editing === 'new' ? '新增健康规则' : `编辑规则：${editing ? editing.tag : ''}`}
        onClose={() => setEditing(null)}
      >
        <form onSubmit={(e) => void handleSave(e)}>
          <Field label="标签（tag）" hint="唯一标识，例如：糖尿病、高血压。已存在的标签会覆盖更新。">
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
          {saveMutation.isError ? (
            <div className="error-banner" style={{ marginBottom: 12 }}>
              {saveMutation.error instanceof Error ? saveMutation.error.message : '保存失败'}
            </div>
          ) : null}
          <div className="dialog-actions">
            <Button variant="ghost" onClick={() => setEditing(null)} disabled={saveMutation.isPending}>
              取消
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? '保存中…' : '保存'}
            </Button>
          </div>
        </form>
      </Dialog>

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
