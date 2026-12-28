// AI 渠道：按文本与视觉能力分栏管理渠道、模型和路由参数。

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BrainCircuit, CloudDownload, Database, Eye, Gauge, KeyRound, Plus, Power, RotateCw, Search, Settings2, ShieldCheck, Trash2, TriangleAlert, Zap } from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createAiChannel, deleteAiChannel, discoverAiChannelModels, fetchAiPool, fetchAiUsage, saveAiPool, testAiChannel, testAllAiChannels, updateAiChannel } from '../api/admin';
import { AnimatedNumber, Button, Card, Dialog, ErrorState, Field, LoadingState, PageHeader, ProviderLogo } from '../components/ui';
import { cn } from '../lib/cn';
import { formatDateTime } from '../lib/format';
import { updateCardSpotlight } from '../lib/motion';
import type { AiChannel, AiDeployment, AiDiscoveredModel, AiPoolKind, AiProviderType } from '../types';

const STATUS_LABELS = { healthy: '正常', degraded: '异常', untested: '待测试', disabled: '已停用' };
const KIND_COPY = {
  text: { label: '文本渠道', short: '文本', description: '营养分析、食谱推荐和结构化内容生成', icon: BrainCircuit },
  vision: { label: '视觉渠道', short: '视觉', description: '食物识别、图片解析和食谱草稿生成', icon: Eye },
  embedding: { label: 'Embedding 渠道', short: '向量', description: '食谱向量化与语义检索', icon: Database },
};
type ChannelForm = { name: string; provider_type: AiProviderType; base_url: string; credential: string };
type ChannelSettingsTab = 'models' | 'routing' | 'connection';
type ChannelConnectionForm = { name: string; base_url: string; credential: string };
const EMPTY_CHANNEL: ChannelForm = { name: '', provider_type: 'zhipu', base_url: 'https://open.bigmodel.cn/api/paas/v4', credential: '' };

function createDeployment(channelId: number, model: string, kind: AiPoolKind): AiDeployment {
  return { channel_id: channelId, pool_kind: kind, upstream_model: model, display_name: model, enabled: true, priority: 100, weight: 100, timeout_seconds: 60, max_retries: 1, cooldown_seconds: 60, monthly_token_quota: null };
}

function mergeModels(rows: AiDeployment[], channelId: number, models: string[], kind: AiPoolKind) {
  const existing = new Set(rows.map((item) => `${item.channel_id}:${item.upstream_model}`));
  return [...rows, ...models.filter((model) => !existing.has(`${channelId}:${model}`)).map((model) => createDeployment(channelId, model, kind))];
}

function StatusLight({ channel }: { channel: AiChannel }) {
  const reducedMotion = useReducedMotion();
  const status = channel.enabled ? channel.status : 'disabled';
  return <span className={cn('channel-status-light', `is-${status}`)} aria-label={STATUS_LABELS[status]}><motion.span animate={status !== 'disabled' && !reducedMotion ? { opacity: [0.72, 0, 0.72], scale: [1, 2, 1] } : undefined} transition={{ duration: status === 'degraded' ? 1.15 : 1.8, repeat: Infinity, ease: 'easeInOut' }} /></span>;
}

export default function AiPoolPage() {
  const queryClient = useQueryClient();
  const reducedMotion = useReducedMotion();
  const [activeKind, setActiveKind] = useState<AiPoolKind>('text');
  const [addRowOpen, setAddRowOpen] = useState(false);
  const [form, setForm] = useState<ChannelForm>(EMPTY_CHANNEL);
  const [textRows, setTextRows] = useState<AiDeployment[]>([]);
  const [visionRows, setVisionRows] = useState<AiDeployment[]>([]);
  const [embeddingRows, setEmbeddingRows] = useState<AiDeployment[]>([]);
  const [settingsChannel, setSettingsChannel] = useState<AiChannel | null>(null);
  const [settingsTab, setSettingsTab] = useState<ChannelSettingsTab>('models');
  const [connectionForm, setConnectionForm] = useState<ChannelConnectionForm>({ name: '', base_url: '', credential: '' });
  const [modelSearch, setModelSearch] = useState('');
  const [manualModel, setManualModel] = useState('');
  const [modelSelections, setModelSelections] = useState<Record<string, boolean>>({});
  const [routingDraft, setRoutingDraft] = useState<AiDeployment[]>([]);
  const [deleteChannel, setDeleteChannel] = useState<AiChannel | null>(null);
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);

  const poolQuery = useQuery({ queryKey: ['ai-pool'], queryFn: fetchAiPool });
  const usageQuery = useQuery({ queryKey: ['ai-pool-usage'], queryFn: () => fetchAiUsage(30) });

  useEffect(() => {
    if (!poolQuery.data) return;
    setTextRows(poolQuery.data.channels.flatMap((channel) => channel.deployments.filter((item) => item.pool_kind === 'text')));
    setVisionRows(poolQuery.data.channels.flatMap((channel) => channel.deployments.filter((item) => item.pool_kind === 'vision')));
    setEmbeddingRows(poolQuery.data.channels.flatMap((channel) => channel.deployments.filter((item) => item.pool_kind === 'embedding')));
  }, [poolQuery.data]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['ai-pool'] });
    void queryClient.invalidateQueries({ queryKey: ['ai-pool-usage'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
  };
  const rowsForKind = (kind: AiPoolKind) => kind === 'text' ? textRows : kind === 'vision' ? visionRows : embeddingRows;

  const createMutation = useMutation({
    mutationFn: createAiChannel,
    onSuccess: (result) => {
      setAddRowOpen(false);
      setForm(EMPTY_CHANNEL);
      setActiveKind(result.channel.pool_kind);
      setMessage({ tone: 'success', text: `${KIND_COPY[result.channel.pool_kind].label}已创建，请继续导入模型。` });
      refresh();
      setTimeout(() => openChannelSettings(result.channel), 0);
    },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '创建渠道失败' }),
  });
  const connectionMutation = useMutation({
    mutationFn: async () => {
      if (!settingsChannel) return;
      const credential = connectionForm.credential.trim();
      await updateAiChannel(settingsChannel.id, {
        name: connectionForm.name.trim(),
        base_url: connectionForm.base_url.trim(),
        ...(credential ? { credential } : {}),
      });
    },
    onSuccess: () => {
      setSettingsChannel(null);
      setMessage({ tone: 'success', text: '渠道连接配置已更新；如修改了 Base URL 或 API Key，请重新测试渠道。' });
      refresh();
    },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '更新渠道连接配置失败' }),
  });
  const testMutation = useMutation({
    mutationFn: ({ channel, deployment }: { channel: AiChannel; deployment: AiDeployment }) => testAiChannel(channel.id, deployment.id),
    onSuccess: (result) => { setMessage({ tone: 'success', text: `${KIND_COPY[activeKind].short}渠道测试通过：${result.model}，${result.latency_ms} ms。` }); refresh(); },
    onError: (error) => { setMessage({ tone: 'error', text: error instanceof Error ? error.message : '渠道测试失败' }); refresh(); },
  });
  const batchTestMutation = useMutation({
    mutationFn: (kind: AiPoolKind) => testAllAiChannels(kind),
    onSuccess: (result) => { const { passed, failed } = result.summary; setMessage({ tone: failed ? 'error' : 'success', text: `${KIND_COPY[activeKind].short}渠道测试完成：${passed} 个通过，${failed} 个失败。` }); refresh(); },
    onError: (error) => { setMessage({ tone: 'error', text: error instanceof Error ? error.message : '批量测试失败' }); refresh(); },
  });
  const toggleMutation = useMutation({
    mutationFn: (channel: AiChannel) => updateAiChannel(channel.id, { enabled: !channel.enabled }),
    onSuccess: refresh,
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '更新渠道状态失败' }),
  });
  const deleteMutation = useMutation({
    mutationFn: (channelId: number) => deleteAiChannel(channelId),
    onSuccess: () => {
      const name = deleteChannel?.name ?? '渠道';
      setDeleteChannel(null);
      setMessage({ tone: 'success', text: `${name}及其 API Key、文本/视觉路由已删除。` });
      refresh();
    },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '删除渠道失败' }),
  });
  const discoveryMutation = useMutation({
    mutationFn: discoverAiChannelModels,
    onSuccess: (result) => setModelSelections(Object.fromEntries(result.models.map((model) => [model.id, false]))),
  });
  const importMutation = useMutation({
    mutationFn: async () => {
      if (!settingsChannel) return [];
      const selected = Object.entries(modelSelections).filter(([, enabled]) => enabled).map(([model]) => model);
      const channelKind = settingsChannel.pool_kind;
      const currentRows = rowsForKind(channelKind);
      const models = [...new Set(selected)];
      const manual = manualModel.trim();
      if (manual) models.push(manual);
      const nextRows = mergeModels(currentRows, settingsChannel.id, models, channelKind);
      await saveAiPool(channelKind, nextRows);
      return nextRows.filter((item) => item.channel_id === settingsChannel.id);
    },
    onSuccess: (rows) => { setRoutingDraft(rows.map((item) => ({ ...item }))); setSettingsTab('routing'); setMessage({ tone: 'success', text: `模型已导入${KIND_COPY[activeKind].label}，可继续调整路由。` }); refresh(); },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '导入模型失败' }),
  });
  const routingMutation = useMutation({
    mutationFn: async () => {
      if (!settingsChannel) return;
      const others = rowsForKind(settingsChannel.pool_kind).filter((item) => item.channel_id !== settingsChannel.id);
      await saveAiPool(settingsChannel.pool_kind, [...others, ...routingDraft]);
    },
    onSuccess: () => { setMessage({ tone: 'success', text: '路由参数已保存。' }); refresh(); },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '保存路由参数失败' }),
  });

  const openChannelSettings = (channel: AiChannel) => {
    setActiveKind(channel.pool_kind);
    setSettingsChannel(channel);
    setSettingsTab('models');
    setModelSearch('');
    setManualModel('');
    setModelSelections({});
    setRoutingDraft(rowsForKind(channel.pool_kind).filter((item) => item.channel_id === channel.id).map((item) => ({ ...item })));
    setConnectionForm({ name: channel.name, base_url: channel.base_url, credential: '' });
    discoveryMutation.reset();
    discoveryMutation.mutate(channel.id);
  };
  const handleCreate = (event: FormEvent) => {
    event.preventDefault();
    setMessage(null);
    const normalizedName = form.name.trim().toLocaleLowerCase();
    const existing = poolQuery.data?.channels.find((channel) => channel.pool_kind === activeKind && channel.name.trim().toLocaleLowerCase() === normalizedName);
    if (existing) {
      setAddRowOpen(false);
      setMessage({ tone: 'success', text: `“${existing.name}”已存在，已打开原渠道继续导入模型。` });
      openChannelSettings(existing);
      return;
    }
    createMutation.mutate({ ...form, pool_kind: activeKind });
  };
  const patchRouting = (index: number, patch: Partial<AiDeployment>) => setRoutingDraft((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, ...patch } : row));

  const visibleModels = useMemo(() => {
    const models = [...(discoveryMutation.data?.models ?? [])];
    const compatible = models.filter((model) => model.capabilities?.includes(activeKind));
    const keyword = modelSearch.trim().toLowerCase();
    const filtered = keyword ? compatible.filter((model) => `${model.id} ${model.owned_by}`.toLowerCase().includes(keyword)) : compatible;
    return filtered.sort((left, right) => left.id.localeCompare(right.id));
  }, [activeKind, discoveryMutation.data?.models, modelSearch]);
  const selectedCount = Object.values(modelSelections).filter(Boolean).length + (manualModel.trim() ? 1 : 0);

  if (poolQuery.isLoading) return <LoadingState text="正在加载 AI 渠道…" />;
  if (poolQuery.isError || !poolQuery.data) return <ErrorState message={poolQuery.error instanceof Error ? poolQuery.error.message : '加载 AI 渠道失败'} onRetry={() => void poolQuery.refetch()} />;

  const { channels, provider_presets: presets } = poolQuery.data;
  const activeRows = rowsForKind(activeKind);
  const visibleChannels = channels.filter((channel) => channel.pool_kind === activeKind);
  const configuredChannels = visibleChannels.length;
  const healthyCount = visibleChannels.filter((channel) => channel.enabled && channel.status === 'healthy').length;
  const ActiveIcon = KIND_COPY[activeKind].icon;

  return <>
    <PageHeader title="AI 渠道" subtitle="文本与视觉能力分开配置；每个渠道直接管理 Base URL、API Key、模型和路由参数。" />
    {message ? <div className={`notice notice-${message.tone}`}>{message.text}</div> : null}
    {!poolQuery.data.master_key_configured ? <div className="notice notice-warning ai-pool-warning"><TriangleAlert size={18} /><div><strong>号池主密钥尚未配置</strong><span>请先设置 AI_CHANNEL_MASTER_KEY，才能加密保存渠道 API Key。</span></div></div> : null}

    <div className="ai-channel-tabs" role="tablist" aria-label="AI 渠道类型">
      {(Object.keys(KIND_COPY) as AiPoolKind[]).map((kind) => {
        const item = KIND_COPY[kind];
        const Icon = item.icon;
        const count = channels.filter((channel) => channel.pool_kind === kind).length;
        return <motion.button type="button" role="tab" aria-selected={activeKind === kind} className={cn('ai-channel-tab', activeKind === kind && 'is-active')} onClick={() => { setActiveKind(kind); setAddRowOpen(false); }} whileTap={{ scale: 0.985 }} key={kind}>
          {activeKind === kind ? <motion.span className="ai-channel-tab-active" layoutId="ai-channel-tab" transition={{ type: 'spring', stiffness: 360, damping: 30 }} /> : null}
          <span className="ai-channel-tab-icon"><Icon size={21} /></span><span><strong>{item.label}</strong><small>{item.description}</small></span><b>{count}</b>
        </motion.button>;
      })}
    </div>

    <div className="ai-pool-stats">
      {[{ icon: ActiveIcon, label: `${KIND_COPY[activeKind].short}渠道`, value: configuredChannels }, { icon: ShieldCheck, label: '健康渠道', value: healthyCount }, { icon: Zap, label: '近 30 天尝试', value: usageQuery.data?.attempts }, { icon: Gauge, label: '调用成功率', value: usageQuery.data?.success_rate, suffix: '%', decimals: 1 }].map((item, index) => <motion.div className="fx-stat-card" onPointerMove={updateCardSpotlight} key={`${activeKind}-${item.label}`} initial={reducedMotion ? false : { opacity: 0, y: 12, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} whileHover={reducedMotion ? undefined : { y: -5, scale: 1.012 }} transition={{ type: 'spring', stiffness: 300, damping: 26, delay: index * 0.045 }}><span className="ai-stat-icon"><item.icon size={17} /></span><span>{item.label}</span><strong><AnimatedNumber value={item.value} suffix={item.suffix} decimals={item.decimals} /></strong></motion.div>)}
    </div>

    <Card title={`${KIND_COPY[activeKind].label}列表`} subtitle={`这里创建的渠道固定属于${KIND_COPY[activeKind].label}，只能导入同类型模型。`} actions={<div className="ai-pool-card-actions"><Button variant="secondary" size="sm" disabled={batchTestMutation.isPending || !activeRows.length} onClick={() => batchTestMutation.mutate(activeKind)}><RotateCw className={batchTestMutation.isPending ? 'is-spinning' : ''} size={15} />{batchTestMutation.isPending ? '测试中…' : `测试全部${KIND_COPY[activeKind].short}渠道`}</Button><Button size="sm" onClick={() => setAddRowOpen((value) => !value)}><Plus size={15} /> 新增{KIND_COPY[activeKind].short}渠道</Button></div>}>
      <AnimatePresence initial={false}>{addRowOpen ? <motion.form className="channel-create-row" onSubmit={handleCreate} initial={reducedMotion ? false : { opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={reducedMotion ? undefined : { opacity: 0, height: 0 }}>
        <label><span>{KIND_COPY[activeKind].short}供应商</span><select value={form.provider_type} onChange={(event) => { const provider = event.target.value as AiProviderType; setForm({ ...form, provider_type: provider, base_url: presets[provider].base_url }); }}>{Object.entries(presets).map(([key, preset]) => <option value={key} key={key}>{preset.label}</option>)}</select></label>
        <label><span>渠道名称</span><input required value={form.name} placeholder={`例如 ${KIND_COPY[activeKind].short}主渠道`} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
        <label className="channel-create-url"><span>Base URL</span><input required value={form.base_url} placeholder="https://api.example.com/v1" onChange={(event) => setForm({ ...form, base_url: event.target.value })} /></label>
        <label><span>API Key</span><input required type="password" autoComplete="new-password" value={form.credential} placeholder="sk-••••••••" onChange={(event) => setForm({ ...form, credential: event.target.value })} /></label>
        <div className="channel-create-actions"><Button variant="ghost" size="sm" onClick={() => setAddRowOpen(false)}>取消</Button><Button type="submit" size="sm" disabled={createMutation.isPending}>{createMutation.isPending ? '保存中…' : '保存并导入模型'}</Button></div>
      </motion.form> : null}</AnimatePresence>

      <div className="channel-table"><div className="channel-table-head"><span>渠道</span><span>Base URL / API Key</span><span>{KIND_COPY[activeKind].short}模型</span><span>状态</span><span>操作</span></div><div className="channel-table-body">{visibleChannels.map((channel, index) => {
        const deployments = activeRows.filter((item) => item.channel_id === channel.id);
        const testDeployment = deployments.find((item) => item.enabled);
        const status = channel.enabled ? channel.status : 'disabled';
        const testing = testMutation.isPending && testMutation.variables?.channel.id === channel.id;
        return <motion.article layout={!reducedMotion} key={`${activeKind}-${channel.id}`} className={cn('channel-row channel-row-single-pool', !channel.enabled && 'is-disabled')} initial={reducedMotion ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: reducedMotion ? 0 : index * 0.035 }} whileHover={reducedMotion ? undefined : { y: -2, backgroundColor: '#fffaf5' }}>
          <div className="channel-identity" data-label="渠道"><span className="channel-provider-icon"><ProviderLogo provider={channel.provider_type} size={20} /></span><span><strong>{channel.name}</strong><small>{presets[channel.provider_type]?.label ?? channel.provider_type}</small></span></div>
          <div className="channel-connection" data-label="连接信息"><span className="channel-endpoint" title={channel.base_url}>{channel.base_url}</span><span className="channel-key"><KeyRound size={13} />{channel.credential_masked ?? '未配置 API Key'}</span></div>
          <div className="channel-models" data-label={`${KIND_COPY[activeKind].short}模型`}>{deployments.length ? deployments.slice(0, 3).map((deployment) => <span className="channel-model-chip" key={deployment.id ?? deployment.upstream_model}><ProviderLogo provider={channel.provider_type} size={13} />{deployment.upstream_model}</span>) : <span className="channel-model-empty">尚未导入模型</span>}{deployments.length > 3 ? <span className="channel-model-more">+{deployments.length - 3}</span> : null}</div>
          <div className="channel-status" data-label="状态"><span className={cn('channel-status-label', `is-${status}`)}><StatusLight channel={channel} />{STATUS_LABELS[status]}</span><small>{channel.last_tested_at ? formatDateTime(channel.last_tested_at) : '尚未测试'}</small></div>
          <div className="channel-actions" data-label="操作"><Button variant="secondary" size="sm" disabled={!channel.has_credential || !testDeployment || testMutation.isPending} onClick={() => testDeployment && testMutation.mutate({ channel, deployment: testDeployment })}><RotateCw className={testing ? 'is-spinning' : ''} size={14} />{testing ? '测试中' : '测试'}</Button><Button variant="ghost" size="sm" onClick={() => openChannelSettings(channel)}><Settings2 size={14} />渠道设置</Button><Button variant="ghost" size="sm" disabled={toggleMutation.isPending} onClick={() => toggleMutation.mutate(channel)}><Power size={14} />{channel.enabled ? '停用' : '启用'}</Button><Button variant="danger" size="sm" onClick={() => setDeleteChannel(channel)}><Trash2 size={14} />删除</Button></div>
          {channel.last_error && deployments.length ? <div className="channel-error"><TriangleAlert size={13} /><span>{channel.last_error}</span></div> : null}
        </motion.article>;
      })}{!visibleChannels.length ? <div className="ai-pool-empty">当前还没有{KIND_COPY[activeKind].label}，请先创建渠道。</div> : null}</div></div>
    </Card>

    <Card title="近 30 天渠道用量" subtitle="按实际成功调用统计 Token 和平均延迟。"><div className="table-wrap"><table className="table ai-usage-table"><thead><tr><th>渠道</th><th>供应商</th><th>调用</th><th>输入 Token</th><th>输出 Token</th><th>总 Token</th><th>平均延迟</th></tr></thead><tbody>{(usageQuery.data?.channels ?? []).map((item) => <tr key={item.channel_id}><td><strong>{item.channel_name}</strong></td><td>{presets[item.provider_type]?.label}</td><td>{item.calls}</td><td>{item.prompt_tokens.toLocaleString()}</td><td>{item.completion_tokens.toLocaleString()}</td><td>{item.total_tokens.toLocaleString()}</td><td>{item.average_latency_ms} ms</td></tr>)}</tbody></table></div></Card>

    <Dialog open={Boolean(settingsChannel)} wide title={`渠道设置 · ${settingsChannel?.name ?? ''}`} onClose={() => setSettingsChannel(null)}><div className="channel-settings-panel">
      {settingsChannel ? <div className="channel-settings-summary"><span className="channel-provider-icon"><ProviderLogo provider={settingsChannel.provider_type} size={22} /></span><span><strong>{settingsChannel.name}</strong><small>{presets[settingsChannel.provider_type]?.label} · {KIND_COPY[settingsChannel.pool_kind].label}</small></span><span><small>Base URL</small><strong title={settingsChannel.base_url}>{settingsChannel.base_url}</strong></span><span><small>当前密钥</small><strong>{settingsChannel.credential_masked ?? '未配置'}</strong></span></div> : null}
      <div className="channel-settings-tabs" role="tablist" aria-label="渠道设置栏目">
        {([['models', '模型管理', CloudDownload], ['routing', '路由参数', Settings2], ['connection', '连接配置', KeyRound]] as const).map(([value, label, Icon]) => <button type="button" role="tab" aria-selected={settingsTab === value} className={settingsTab === value ? 'active' : ''} onClick={() => setSettingsTab(value)} key={value}><Icon size={15} />{label}</button>)}
      </div>
      {settingsTab === 'models' ? <div className="model-import-dialog channel-settings-content"><p>已合并上游实时发现与供应商官方目录。当前选择会直接加入{KIND_COPY[activeKind].label}。</p>
        {discoveryMutation.isPending ? <div className="model-discovery-state"><RotateCw className="is-spinning" size={20} />正在读取模型…</div> : discoveryMutation.isError ? <div className="notice notice-error">{discoveryMutation.error instanceof Error ? discoveryMutation.error.message : '读取模型失败'}<Button variant="secondary" size="sm" onClick={() => settingsChannel && discoveryMutation.mutate(settingsChannel.id)}>重试</Button></div> : <>
          {discoveryMutation.data?.warning ? <div className="model-catalog-note"><TriangleAlert size={15} /><span>{discoveryMutation.data.warning}</span></div> : null}
          <div className="model-import-toolbar"><label><Search size={15} /><input value={modelSearch} placeholder={`搜索 ${visibleModels.length} 个${KIND_COPY[activeKind].short}模型`} onChange={(event) => setModelSearch(event.target.value)} /></label><span>已选 {selectedCount} 个</span></div>
          <div className="model-import-list"><div className="model-import-head"><span>模型</span><span>适用能力</span><span>选择</span></div>{visibleModels.map((model: AiDiscoveredModel) => {
            const imported = Boolean(settingsChannel && activeRows.some((item) => item.channel_id === settingsChannel.id && item.upstream_model === model.id));
            const recommended = model.capabilities?.includes(activeKind);
            return <label className={cn('model-import-row', recommended && 'is-recommended', imported && 'is-imported')} key={model.id}><span className="model-import-name"><span className="model-provider-mark"><ProviderLogo provider={settingsChannel?.provider_type ?? ''} size={18} /></span><span><strong>{model.id}</strong><small>{model.source?.includes('catalog') ? '官方目录' : model.owned_by || '上游发现'}</small></span></span><span><em className={recommended ? 'model-capability-match' : ''}>{recommended ? KIND_COPY[activeKind].label : model.capabilities?.includes('vision') ? '视觉模型' : '文本模型'}</em></span><span><input type="checkbox" disabled={imported} checked={imported || Boolean(modelSelections[model.id])} onChange={(event) => setModelSelections({ ...modelSelections, [model.id]: event.target.checked })} />{imported ? '已导入' : '导入'}</span></label>;
          })}{!visibleModels.length ? <div className="ai-pool-empty">没有匹配的模型，可在下方手动填写。</div> : null}</div>
        </>}
        <section className="manual-model-panel">
          <div><strong>手动新增模型</strong><span>上游没有模型发现接口时，直接填写调用所需的模型标识。</span></div>
          <div className="manual-model-fields">
            <Field label="模型标识" optional><input value={manualModel} placeholder={activeKind === 'vision' ? '例如 glm-4.6v' : activeKind === 'embedding' ? '例如 text-embedding-3-small' : '例如 gpt-5-mini'} onChange={(event) => setManualModel(event.target.value)} /></Field>
            <Field label="渠道能力" hint="渠道类型创建后固定，不能跨池导入。"><select value={settingsChannel?.pool_kind ?? activeKind} disabled><option value="text">文本模型</option><option value="vision">视觉模型</option><option value="embedding">向量模型</option></select></Field>
          </div>
        </section>
        <div className="dialog-actions"><Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button><Button disabled={!selectedCount || importMutation.isPending} onClick={() => importMutation.mutate()}><CloudDownload size={15} />{importMutation.isPending ? '导入中…' : `导入 ${selectedCount} 个模型`}</Button></div>
      </div> : null}
      {settingsTab === 'routing' ? <div className="routing-dialog channel-settings-content"><p>优先级数值越小越先使用，同优先级按权重分流；失败后会按冷却时间自动切换下一模型。</p>{routingDraft.length ? <div className="routing-list">{routingDraft.map((row, index) => <div className="routing-row" key={row.id ?? row.upstream_model}><div className="routing-model"><ProviderLogo provider={settingsChannel?.provider_type ?? ''} size={18} /><strong>{row.upstream_model}</strong></div><label><span>优先级</span><input type="number" min="1" value={row.priority} onChange={(event) => patchRouting(index, { priority: Number(event.target.value) })} /></label><label><span>权重</span><input type="number" min="1" value={row.weight} onChange={(event) => patchRouting(index, { weight: Number(event.target.value) })} /></label><label><span>超时</span><input type="number" min="3" max="300" value={row.timeout_seconds} onChange={(event) => patchRouting(index, { timeout_seconds: Number(event.target.value) })} /></label><label><span>月 Token 上限</span><input type="number" min="1" value={row.monthly_token_quota ?? ''} placeholder="不限" onChange={(event) => patchRouting(index, { monthly_token_quota: event.target.value ? Number(event.target.value) : null })} /></label><label className="routing-enabled"><span>启用</span><input type="checkbox" checked={row.enabled} onChange={(event) => patchRouting(index, { enabled: event.target.checked })} /></label><button type="button" className="icon-button danger" title="移除模型" onClick={() => setRoutingDraft((rows) => rows.filter((_, rowIndex) => rowIndex !== index))}><Trash2 size={16} /></button></div>)}</div> : <div className="ai-pool-empty">请先在“模型管理”中导入模型，再配置路由参数。</div>}<div className="dialog-actions"><Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button><Button disabled={!routingDraft.length || routingMutation.isPending} onClick={() => routingMutation.mutate()}>{routingMutation.isPending ? '保存中…' : '保存路由参数'}</Button></div></div> : null}
      {settingsTab === 'connection' ? <div className="dialog-form channel-settings-content"><div className="credential-note"><KeyRound size={18} /><span>名称与 Base URL 可随时修改；新 API Key 留空会保留当前密钥，完整密钥不会出现在接口响应或日志中。</span></div><Field label="渠道名称"><input required value={connectionForm.name} placeholder="例如文本主渠道" onChange={(event) => setConnectionForm({ ...connectionForm, name: event.target.value })} /></Field><Field label="Base URL" hint="填写 OpenAI 兼容接口的根地址，保存时会自动移除末尾斜杠。"><input required inputMode="url" value={connectionForm.base_url} placeholder="https://api.example.com/v1" onChange={(event) => setConnectionForm({ ...connectionForm, base_url: event.target.value })} /></Field><Field label="新 API Key" optional hint={`留空保留当前密钥 ${settingsChannel?.credential_masked ?? ''}`}><input type="password" autoComplete="new-password" value={connectionForm.credential} placeholder="不修改时请留空" onChange={(event) => setConnectionForm({ ...connectionForm, credential: event.target.value })} /></Field><div className="dialog-actions"><Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button><Button disabled={!connectionForm.name.trim() || !connectionForm.base_url.trim() || connectionMutation.isPending} onClick={() => connectionMutation.mutate()}>{connectionMutation.isPending ? '保存中…' : '保存连接配置'}</Button></div></div> : null}
    </div></Dialog>

    <Dialog open={Boolean(deleteChannel)} title={`删除渠道 · ${deleteChannel?.name ?? ''}`} onClose={() => !deleteMutation.isPending && setDeleteChannel(null)}><div className="dialog-form"><div className="delete-channel-warning"><TriangleAlert size={20} /><div><strong>这会永久删除整条 API 渠道</strong><span>加密保存的 API Key，以及该渠道下的{deleteChannel ? KIND_COPY[deleteChannel.pool_kind].short : ''}模型路由都会一并删除；历史用量记录仍会保留。</span></div></div>{deleteChannel ? <div className="delete-channel-summary"><ProviderLogo provider={deleteChannel.provider_type} size={20} /><span><strong>{deleteChannel.name}</strong><small>{presets[deleteChannel.provider_type]?.label} · {KIND_COPY[deleteChannel.pool_kind].label} · {deleteChannel.deployments.length} 个模型路由</small></span></div> : null}<div className="dialog-actions"><Button variant="secondary" disabled={deleteMutation.isPending} onClick={() => setDeleteChannel(null)}>取消</Button><Button variant="danger" disabled={deleteMutation.isPending} onClick={() => deleteChannel && deleteMutation.mutate(deleteChannel.id)}>{deleteMutation.isPending ? '删除中…' : '确认删除渠道'}</Button></div></div></Dialog>
  </>;
}
