// 外部食谱来源：配置允许抓取的站点并手动触发采集。

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import {
  crawlAllRecipeSources,
  crawlRecipeSource,
  createRecipeSource,
  deleteRecipeSource,
  fetchRecipeSources,
  updateRecipeSource,
} from '../api/admin';
import { Button, Card, Field } from './ui';
import type { RecipeSource } from '../types';

const SOURCE_TYPE_LABELS: Record<RecipeSource['source_type'], string> = {
  themealdb_api: '公开食谱 API',
  html: 'HTML 页面（JSON-LD）',
};

export default function ExternalRecipeSources() {
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [sourceType, setSourceType] = useState<RecipeSource['source_type']>('html');
  const [description, setDescription] = useState('');
  const [keyword, setKeyword] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const query = useQuery({ queryKey: ['recipe-sources'], queryFn: fetchRecipeSources });
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ['recipe-sources'] });
  const invalidateRecipes = () => void queryClient.invalidateQueries({ queryKey: ['server-recipes'] });

  const createMutation = useMutation({
    mutationFn: createRecipeSource,
    onSuccess: () => {
      setName('');
      setBaseUrl('');
      setDescription('');
      setError('');
      refresh();
    },
    onError: (err) => setError(err instanceof Error ? err.message : '新增来源失败'),
  });
  const updateMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) => updateRecipeSource(id, { enabled }),
    onSuccess: refresh,
    onError: (err) => setError(err instanceof Error ? err.message : '更新来源失败'),
  });
  const deleteMutation = useMutation({
    mutationFn: deleteRecipeSource,
    onSuccess: refresh,
    onError: (err) => setError(err instanceof Error ? err.message : '删除来源失败'),
  });
  const crawlMutation = useMutation({
    mutationFn: (sourceId: number) => crawlRecipeSource(sourceId, keyword || undefined),
    onSuccess: (result) => {
      setError('');
      setMessage(`采集完成：写入 ${result.imported.length} 条，来源 ${result.sources.join('、') || '无'}${result.errors.length ? `，警告：${result.errors.join('；')}` : ''}`);
      invalidateRecipes();
    },
    onError: (err) => setError(err instanceof Error ? err.message : '采集失败'),
  });
  const crawlAllMutation = useMutation({
    mutationFn: () => crawlAllRecipeSources(keyword || undefined),
    onSuccess: (result) => {
      setError('');
      setMessage(`批量采集完成：写入 ${result.imported.length} 条${result.errors.length ? `，警告：${result.errors.join('；')}` : ''}`);
      invalidateRecipes();
    },
    onError: (err) => setError(err instanceof Error ? err.message : '批量采集失败'),
  });

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      setError('请填写来源名称和地址');
      return;
    }
    setError('');
    createMutation.mutate({ name: name.trim(), base_url: baseUrl.trim(), source_type: sourceType, description: description.trim(), enabled: true });
  };

  const sources = query.data?.sources ?? [];

  return (
    <Card
      title="外部食谱来源"
      subtitle="配置允许抓取的外部站点。采集结果会写入服务器食谱库，供推荐 Agent 使用。"
      actions={
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input value={keyword} onChange={(event) => setKeyword(event.target.value)} placeholder="采集关键词（可选）" style={{ padding: '6px 10px', borderRadius: 10 }} />
          <Button variant="secondary" size="sm" disabled={crawlAllMutation.isPending} onClick={() => crawlAllMutation.mutate()}>
            {crawlAllMutation.isPending ? '采集中…' : '采集全部启用来源'}
          </Button>
        </div>
      }
    >
      {message ? <div className="notice notice-success" style={{ marginBottom: 12 }}>{message}</div> : null}
      {error ? <div className="error-banner" style={{ marginBottom: 12 }}>{error}</div> : null}
      <table className="table" style={{ marginBottom: 18 }}>
        <thead>
          <tr>
            <th>名称</th>
            <th>地址</th>
            <th>类型</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((source) => (
            <tr key={source.id}>
              <td>
                <strong>{source.name}</strong>
                {source.description ? <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{source.description}</div> : null}
              </td>
              <td><span style={{ wordBreak: 'break-all' }}>{source.base_url}</span></td>
              <td>{SOURCE_TYPE_LABELS[source.source_type] || source.source_type}</td>
              <td>{source.enabled ? '已启用' : '未启用'}</td>
              <td>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <Button size="sm" disabled={crawlMutation.isPending} onClick={() => crawlMutation.mutate(source.id)}>立即采集</Button>
                  <Button size="sm" variant="secondary" disabled={updateMutation.isPending} onClick={() => updateMutation.mutate({ id: source.id, enabled: !source.enabled })}>
                    {source.enabled ? '停用' : '启用'}
                  </Button>
                  <Button size="sm" variant="danger" disabled={deleteMutation.isPending} onClick={() => deleteMutation.mutate(source.id)}>删除</Button>
                </div>
              </td>
            </tr>
          ))}
          {!sources.length ? <tr><td colSpan={5}>暂无外部来源，请在下方添加。</td></tr> : null}
        </tbody>
      </table>
      <form onSubmit={handleSubmit} className="grid-2" style={{ gap: 12 }}>
        <Field label="来源名称"><input value={name} onChange={(event) => setName(event.target.value)} placeholder="例如 下厨房" /></Field>
        <Field label="来源地址"><input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://www.xiachufang.com" /></Field>
        <Field label="来源类型">
          <select value={sourceType} onChange={(event) => setSourceType(event.target.value as RecipeSource['source_type'])}>
            <option value="html">HTML 页面（JSON-LD）</option>
            <option value="themealdb_api">公开食谱 API</option>
          </select>
        </Field>
        <Field label="说明" optional><input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="用途或解析规则说明" /></Field>
        <div className="dialog-actions" style={{ gridColumn: '1 / -1' }}>
          <Button type="submit" size="sm" disabled={createMutation.isPending}>{createMutation.isPending ? '保存中…' : '新增来源'}</Button>
        </div>
      </form>
    </Card>
  );
}
