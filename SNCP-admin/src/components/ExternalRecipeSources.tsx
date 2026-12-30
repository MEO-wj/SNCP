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
  useEffect(() => {
    if (result?.created || result?.updated) void client.invalidateQueries({ queryKey: ['server-recipes'] });
  }, [client, result]);
  return (
    <Card title="Cook1Cook 煮一煮">
      <p>按香港时间的发布日期同步。确认采集和使用授权后，需同时打开服务器和此处的开关。</p>
      <div className="grid-2">
        <Button variant="secondary" disabled={!source || toggle.isPending} onClick={() => toggle.mutate()}>
          {source?.enabled ? '停用来源' : '启用来源'}
        </Button>
        <Button disabled={!source?.enabled || busy} onClick={() => submit.mutate('today')}>更新今天</Button>
        <Field label="历史日期"><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        <Button disabled={!source?.enabled || busy || !date} onClick={() => submit.mutate('backfill')}>回拉指定日</Button>
        <Field label="采集指令"><input maxLength={500} placeholder="例如，回拉昨天的食谱" value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
        <Button disabled={!source?.enabled || busy || !message.trim()} onClick={() => submit.mutate('agent')}>交给 Agent 执行</Button>
      </div>
      {error && <p role="alert">{error.message}</p>}
      {result && <div role="status">
        <p>{result.date} {labels[result.status]} {result.message}</p>
        {id && <p>任务 {id}　检查时间 {result.checked_at}</p>}
        {result.discovered != null && <p>发现 {result.discovered}　新增 {result.created}　更新 {result.updated}　跳过 {result.skipped}　待核实 {result.pending}</p>}
        {result.errors?.map((reason, index) => <p key={index}>{reason}</p>)}
      </div>}
    </Card>
  );
}
