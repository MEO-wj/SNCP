import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { fetchRecipeSources, getCook1CookJob, submitCook1Cook, updateRecipeSource } from '../api/admin';
import { Button, Card, Field } from './ui';
import type { RecipeCrawlResult } from '../types';

const labels = {
  queued: '排队中', running: '同步中', partial: '部分完成', completed: '已完成',
  failed: '同步失败', disabled: '未启用', clarify: '需要补充信息',
};

function working(result?: RecipeCrawlResult) {
  return result?.status === 'queued' || result?.status === 'running';
}

export default function ExternalRecipeSources() {
  const client = useQueryClient();
  const [date, setDate] = useState('');
  const [message, setMessage] = useState('');
  const sources = useQuery({ queryKey: ['recipe-sources'], queryFn: fetchRecipeSources });
  const source = sources.data?.sources.find((item) => item.source_type === 'cook1cook');
  const toggle = useMutation({
    mutationFn: () => updateRecipeSource(source!.id, { enabled: !source!.enabled }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['recipe-sources'] }),
  });
  const submit = useMutation({
    mutationFn: (operation: 'today' | 'backfill' | 'agent') => {
      if (operation === 'backfill') return submitCook1Cook(operation, { date });
      if (operation === 'agent') return submitCook1Cook(operation, { message });
      return submitCook1Cook(operation, {});
    },
  });
  const id = submit.data?.job_id;
  const job = useQuery({
    queryKey: ['cook1cook', id],
    queryFn: () => getCook1CookJob(id!),
    enabled: !!id,
    refetchInterval: (q) => working(q.state.data) ? 5000 : false,
  });
  const result = job.data ?? submit.data;
  const busy = submit.isPending || (working(result) && !job.isError);
  const error = toggle.error || submit.error || job.error || sources.error;
  const created = result?.created;
  const updated = result?.updated;
  useEffect(() => {
    if (created || updated) void client.invalidateQueries({ queryKey: ['server-recipes'] });
  }, [client, result?.job_id, created, updated]);
  return (
    <Card title="Cook1Cook 煮一煮">
      <p>按香港时间的发布日期拉取，重复食谱会自动跳过。</p>
      <div className="grid-2">
        <Button disabled={busy} onClick={() => submit.mutate('today')}>拉取今天的食谱</Button>
        <label>
          <input type="checkbox" checked={!!source?.enabled} disabled={!source || toggle.isPending}
            onChange={() => toggle.mutate()} />
          自动补库（定时更新及推荐不足时）
        </label>
        <Field label="历史日期"><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Button disabled={busy || !date} onClick={() => submit.mutate('backfill')}>拉取指定日期</Button>
        <Field label="采集指令"><input maxLength={500} placeholder="例如，回拉昨天的食谱" value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
        <Button disabled={busy || !message.trim()} onClick={() => submit.mutate('agent')}>交给 Agent 执行</Button>
      </div>
      {error && <p role="alert">{error.message}</p>}
      {result && <div role="status">
        <p>{result.date} {labels[result.status]} {result.message}</p>
        {id && <p>任务 {id}　检查时间 {result.checked_at}</p>}
        {result.discovered != null && <p>发现 {result.discovered}　新增 {result.created}　更新 {result.updated}　跳过 {result.skipped}　待核实 {result.pending}</p>}
        {result.status === 'partial' && !!result.pending && <p>还有目录或详情未核实，可再次拉取同一天继续检查。已入库的食谱不会重复新增。</p>}
        {result.errors?.map((reason, index) => <p key={index}>{reason}</p>)}
      </div>}
    </Card>
  );
}
