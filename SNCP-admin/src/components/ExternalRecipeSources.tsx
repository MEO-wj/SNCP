import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, Pause, Play, Square } from 'lucide-react';
import { useEffect, useState } from 'react';
import {
  controlCook1CookJob, fetchRecipeSources, getCook1CookJob, submitCook1Cook, updateRecipeSource,
} from '../api/admin';
import type { RecipeCrawlResult } from '../types';
import { Button, Card, ConfirmDialog } from './ui';

const labels = {
  queued: '排队中', running: '采集中', paused: '已暂停', stopped: '已停止', partial: '部分完成',
  completed: '已完成', failed: '采集失败', disabled: '未启用', clarify: '需要补充信息',
};

function active(result?: RecipeCrawlResult) {
  return result?.status === 'queued' || result?.status === 'running' || result?.status === 'paused';
}

export default function ExternalRecipeSources() {
  const client = useQueryClient();
  const [date, setDate] = useState('');
  const [message, setMessage] = useState('');
  const [stopping, setStopping] = useState<number | null>(null);
  const [jobId, setJobId] = useState<number | 'latest'>('latest');
  const sources = useQuery({ queryKey: ['recipe-sources'], queryFn: fetchRecipeSources });
  const source = sources.data?.sources.find((item) => item.source_type === 'cook1cook');
  const toggle = useMutation({
    mutationFn: () => updateRecipeSource(source!.id, { enabled: !source!.enabled }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['recipe-sources'] }),
  });

  // 刷新页面后恢复最近任务。提交后按具体任务轮询，防止被其他管理员的任务覆盖。
  const jobKey = ['cook1cook', jobId];
  const job = useQuery({
    queryKey: jobKey,
    queryFn: () => getCook1CookJob(jobId),
    refetchOnMount: 'always',
    refetchInterval: (q) => active(q.state.data) ? 3000 : false,
  });
  const submit = useMutation({
    mutationFn: (operation: 'today' | 'backfill' | 'agent') => {
      if (operation === 'backfill') return submitCook1Cook(operation, { date });
      if (operation === 'agent') return submitCook1Cook(operation, { message: message.trim() });
      return submitCook1Cook(operation, {});
    },
    onSuccess: (result) => {
      if (!result.job_id) return;
      client.setQueryData(['cook1cook', result.job_id], result);
      setJobId(result.job_id);
    },
  });
  const control = useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'pause' | 'resume' | 'stop' }) =>
      controlCook1CookJob(id, action),
    onMutate: () => client.cancelQueries({ queryKey: jobKey }),
    onSuccess: (result) => client.setQueryData(jobKey, result),
    onSettled: () => {
      setStopping(null);
      void job.refetch();
    },
  });
  const result = job.data;
  const busy = submit.isPending || job.isLoading || active(result);
  const error = submit.error || job.error || control.error || sources.error || toggle.error;
  const paused = result?.status === 'paused';
  useEffect(() => {
    if (result?.job_id) void client.invalidateQueries({ queryKey: ['recipe-reviews'] });
  }, [client, result?.job_id, result?.collected, result?.status]);

  return (
    <Card>
      <div className="collection-heading">
        <Bot size={34} strokeWidth={1.6} />
        <div>
          <h2 className="card-title">智能采集</h2>
          <p className="card-subtitle">从 Cook1Cook 采集食谱，管理员审核通过后加入正式食谱库。</p>
        </div>
      </div>
      <form className="collection-query" onSubmit={event => {
        event.preventDefault();
        if (!busy && message.trim()) submit.mutate('agent');
      }}>
        <input type="text" aria-label="采集指令" maxLength={500} placeholder="例如，采集 100 道中式家常菜"
          value={message} onChange={event => setMessage(event.target.value)} />
        <Button type="submit" disabled={busy || !message.trim()}>
          {submit.isPending ? '正在规划…' : '开始采集'}
        </Button>
      </form>

      {submit.data && !submit.data.job_id && <p role="status">{submit.data.message || submit.data.errors?.[0] || labels[submit.data.status]}</p>}
      {result?.status && <div className="collection-status">
        <div className="collection-row" role="status">
          <strong>{labels[result.status]}</strong>
          {!!result.goal && <progress aria-label="已送审进度" max={result.goal} value={result.collected ?? 0} />}
          <span>已送审 {result.collected ?? 0}{result.goal ? ` / ${result.goal}` : ''}</span>
          {active(result) && result.job_id && <>
            <Button variant="secondary" size="sm" disabled={control.isPending}
              onClick={() => control.mutate({ id: result.job_id!, action: paused ? 'resume' : 'pause' })}>
              {paused ? <Play size={14} /> : <Pause size={14} />}{paused ? '继续' : '暂停'}
            </Button>
            <Button variant="secondary" size="sm" disabled={control.isPending} onClick={() => setStopping(result.job_id!)}>
              <Square size={13} />停止
            </Button>
          </>}
        </div>
        <div className="collection-info">
          <span>任务 #{result.job_id} · {result.instruction || result.date}</span>
          <span>检查 {result.checked ?? 0} · 跳过 {result.skipped ?? 0}
            {result.failed != null ? ` · 失败 ${result.failed}` : ` · 待核实 ${result.pending ?? 0}`}</span>
        </div>
        {result.message && !paused && result.status !== 'stopped' && result.status !== 'queued' &&
          <div>{result.message}</div>}
        {!!result.errors?.length && <details>
          <summary>查看异常</summary>
          {result.errors.map((reason, index) => <p key={index}>{reason}</p>)}
        </details>}
      </div>}

      <details className="collection-options">
        <summary>按日期采集与自动补库</summary>
        <div className="collection-row">
          <Button variant="secondary" size="sm" disabled={busy} onClick={() => submit.mutate('today')}>采集今天的食谱</Button>
          <input type="date" aria-label="历史日期（香港时间）" value={date} onChange={e => setDate(e.target.value)} />
          <Button variant="secondary" size="sm" disabled={busy || !date} onClick={() => submit.mutate('backfill')}>采集指定日期</Button>
          <label className="checkbox-row">
            <input type="checkbox" checked={!!source?.enabled} disabled={!source || toggle.isPending} onChange={() => toggle.mutate()} />
            自动补库（定时与日常推荐不足时）
          </label>
        </div>
      </details>
      {error && <div className="error-banner" role="alert">{error.message}
        {job.error && <Button variant="ghost" size="sm" onClick={() => void job.refetch()}>重试</Button>}
      </div>}
      <ConfirmDialog open={stopping !== null} title="停止采集" message="停止后无法继续此任务，已送审的食谱会保留在待审核列表中。"
        confirmText="停止采集" loading={control.isPending} onCancel={() => setStopping(null)} onConfirm={() => stopping && control.mutate({ id: stopping, action: 'stop' })} />
    </Card>
  );
}
