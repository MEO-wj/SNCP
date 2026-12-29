// AI 号池：统一管理所有供应商渠道、模型能力标签与部署路由参数。

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, BrainCircuit, Check, ChevronDown, CloudDownload, Gauge, KeyRound, Link2, Plus, Power, RotateCw, Search, Settings2, ShieldCheck, Sparkles, Tag, Trash2, TriangleAlert, Zap, type LucideIcon } from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { createAiChannel, deleteAiChannel, discoverAiChannelModels, fetchAiPool, fetchAiUsage, saveAiChannelDeployments, testAiChannel, testAllAiChannels, updateAiChannel } from '../api/admin';
import { AnimatedNumber, Button, Card, Dialog, ErrorState, Field, LoadingState, PageHeader, ProviderLogo } from '../components/ui';
import { cn } from '../lib/cn';
import { formatDateTime } from '../lib/format';
import type { AiCapability, AiChannel, AiDeployment, AiDiscoveredModel, AiProviderType } from '../types';

const STATUS_LABELS = { healthy: '正常', degraded: '异常', untested: '待测试', disabled: '已停用' };
const CAPABILITY_ORDER: AiCapability[] = ['text', 'vision', 'embedding'];
const CAPABILITY_LABELS: Record<AiCapability, string> = { text: '文本', vision: '视觉', embedding: '向量' };
type ChannelForm = { name: string; provider_type: AiProviderType; base_url: string; credential: string };
type ChannelSettingsTab = 'models' | 'routing' | 'connection';
type ChannelConnectionForm = { name: string; base_url: string; credential: string };
type ImportModelEntry = { id: string; capabilities?: AiCapability[] };
const EMPTY_CHANNEL: ChannelForm = { name: '', provider_type: 'zhipu', base_url: 'https://open.bigmodel.cn/api/paas/v4', credential: '' };

// 能力顺序保持文本、视觉、向量，保证界面标签与后端保存顺序稳定。
function normalizeCapabilities(capabilities?: AiCapability[]): AiCapability[] {
  const selected = new Set(capabilities ?? []);
  const ordered = CAPABILITY_ORDER.filter((item) => selected.has(item));
  return ordered.length ? ordered : ['text'];
}

function toggleCapability(capabilities: AiCapability[] | undefined, capability: AiCapability, checked: boolean): AiCapability[] {
  const selected = new Set(capabilities ?? []);
  if (checked) selected.add(capability);
  else selected.delete(capability);
  return CAPABILITY_ORDER.filter((item) => selected.has(item));
}

function createDeployment(channelId: number, model: string, capabilities: AiCapability[]): AiDeployment {
  return { channel_id: channelId, upstream_model: model, display_name: model, capabilities, enabled: true, priority: 100, weight: 100, timeout_seconds: 60, max_retries: 1, cooldown_seconds: 60, monthly_token_quota: null };
}

function mergeModels(rows: AiDeployment[], channelId: number, models: ImportModelEntry[]): AiDeployment[] {
  const existing = new Set(rows.filter((item) => item.channel_id === channelId).map((item) => item.upstream_model));
  const nextRows = [...rows];
  for (const model of models) {
    const modelId = model.id.trim();
    if (!modelId || existing.has(modelId)) continue;
    existing.add(modelId);
    nextRows.push(createDeployment(channelId, modelId, normalizeCapabilities(model.capabilities)));
  }
  return nextRows;
}

function CapabilityTags({ capabilities }: { capabilities?: AiCapability[] }) {
  const selected = new Set(capabilities ?? []);
  const ordered = CAPABILITY_ORDER.filter((item) => selected.has(item));
  if (!ordered.length) return <span className="capability-tag">未标注</span>;
  return <span className="capability-tags">{ordered.map((item) => <span className={cn('capability-tag', `is-${item}`)} key={item}>{CAPABILITY_LABELS[item]}</span>)}</span>;
}

function ProviderSelect({
  value,
  presets,
  disabled,
  onChange,
}: {
  value: AiProviderType;
  presets: Record<AiProviderType, { label: string; base_url: string }>;
  disabled?: boolean;
  onChange: (provider: AiProviderType) => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const selected = presets[value];

  useEffect(() => {
    if (!open) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  return (
    <div className={cn('provider-select', open && 'is-open')} ref={rootRef}>
      <button
        type="button"
        className="provider-select-trigger"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span className="provider-select-icon"><ProviderLogo provider={value} size={22} /></span>
        <span className="provider-select-copy">
          <strong>{selected?.label ?? value}</strong>
          <small>{selected?.base_url || '自定义 OpenAI 兼容地址'}</small>
        </span>
        <ChevronDown className="provider-select-arrow" size={17} />
      </button>
      {open ? (
        <div className="provider-select-menu" role="listbox">
          {(Object.entries(presets) as Array<[AiProviderType, { label: string; base_url: string }]>).map(([key, preset]) => (
            <button
              type="button"
              role="option"
              aria-selected={key === value}
              className={cn('provider-select-option', key === value && 'is-selected')}
              key={key}
              onClick={() => {
                onChange(key);
                setOpen(false);
              }}
            >
              <span className="provider-select-icon"><ProviderLogo provider={key} size={20} /></span>
              <span className="provider-select-copy">
                <strong>{preset.label}</strong>
                <small>{preset.base_url || '自定义 Base URL'}</small>
              </span>
              {key === value ? <Check size={16} /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function StatusLight({ channel }: { channel: AiChannel }) {
  const reducedMotion = useReducedMotion();
  const status = channel.enabled ? channel.status : 'disabled';
  return <span className={cn('channel-status-light', `is-${status}`)} aria-label={STATUS_LABELS[status]}><motion.span animate={status !== 'disabled' && !reducedMotion ? { opacity: [0.72, 0, 0.72], scale: [1, 2, 1] } : undefined} transition={{ duration: status === 'degraded' ? 1.15 : 1.8, repeat: Infinity, ease: 'easeInOut' }} /></span>;
}

export default function AiPoolPage() {
  const queryClient = useQueryClient();
  const reducedMotion = useReducedMotion();
  const [addRowOpen, setAddRowOpen] = useState(false);
  const [createError, setCreateError] = useState('');
  const [form, setForm] = useState<ChannelForm>(EMPTY_CHANNEL);
  const [settingsChannel, setSettingsChannel] = useState<AiChannel | null>(null);
  const [settingsTab, setSettingsTab] = useState<ChannelSettingsTab>('models');
  const [connectionForm, setConnectionForm] = useState<ChannelConnectionForm>({ name: '', base_url: '', credential: '' });
  const [modelSearch, setModelSearch] = useState('');
  const [manualModel, setManualModel] = useState('');
  const [manualCapabilities, setManualCapabilities] = useState<AiCapability[]>(['text']);
  const [modelSelections, setModelSelections] = useState<Record<string, boolean>>({});
  const [routingDraft, setRoutingDraft] = useState<AiDeployment[]>([]);
  const [deleteChannel, setDeleteChannel] = useState<AiChannel | null>(null);
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null);

  const poolQuery = useQuery({ queryKey: ['ai-pool'], queryFn: fetchAiPool });
  const usageQuery = useQuery({ queryKey: ['ai-pool-usage'], queryFn: () => fetchAiUsage(30) });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['ai-pool'] });
    void queryClient.invalidateQueries({ queryKey: ['ai-pool-usage'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
  };

  const createMutation = useMutation({
    mutationFn: createAiChannel,
    onSuccess: async (result) => {
      setCreateError('');
      setAddRowOpen(false);
      setForm(EMPTY_CHANNEL);
      setMessage({ tone: 'success', text: `渠道“${result.channel.name}”已创建，请继续导入模型。` });
      await queryClient.invalidateQueries({ queryKey: ['ai-pool'] });
      const freshChannels = queryClient.getQueryData<{ channels: AiChannel[] }>(['ai-pool'])?.channels ?? [];
      const fresh = freshChannels.find((item) => item.id === result.channel.id) ?? result.channel;
      refresh();
      openChannelSettings(fresh);
    },
    onError: (error) => {
      const text = error instanceof Error ? error.message : '创建渠道失败';
      setCreateError(text);
      setMessage({ tone: 'error', text });
    },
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
    onSuccess: (result) => { setMessage({ tone: 'success', text: `模型测试通过：${result.model}，${result.latency_ms} ms。` }); refresh(); },
    onError: (error) => { setMessage({ tone: 'error', text: error instanceof Error ? error.message : '渠道测试失败' }); refresh(); },
  });
  const batchTestMutation = useMutation({
    mutationFn: () => testAllAiChannels(),
    onSuccess: (result) => { const { passed, failed } = result.summary; setMessage({ tone: failed ? 'error' : 'success', text: `全部渠道测试完成：${passed} 个通过，${failed} 个失败。` }); refresh(); },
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
      setMessage({ tone: 'success', text: `${name}及其 API Key、全部模型路由已删除。` });
      refresh();
    },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '删除渠道失败' }),
  });
  const discoveryMutation = useMutation({
    mutationFn: discoverAiChannelModels,
    onSuccess: (result) => setModelSelections(Object.fromEntries(result.models.map((model) => [model.id, false]))),
  });
  const discoveryById = useMemo(() => new Map((discoveryMutation.data?.models ?? []).map((model) => [model.id, model])), [discoveryMutation.data?.models]);
  const importMutation = useMutation({
    mutationFn: async () => {
      if (!settingsChannel) return [];
      const entries: ImportModelEntry[] = Object.entries(modelSelections)
        .filter(([, enabled]) => enabled)
        .map(([modelId]) => ({ id: modelId, capabilities: discoveryById.get(modelId)?.capabilities }));
      const manualId = manualModel.trim();
      if (manualId) {
        if (!manualCapabilities.length) throw new Error('手动新增模型至少需要勾选一个能力');
        entries.push({ id: manualId, capabilities: manualCapabilities });
      }
      const nextRows = mergeModels(
        routingDraft.map((row) => ({ ...row, capabilities: normalizeCapabilities(row.capabilities) })),
        settingsChannel.id,
        entries,
      );
      await saveAiChannelDeployments(settingsChannel.id, nextRows);
      return nextRows;
    },
    onSuccess: (rows) => {
      setRoutingDraft(rows);
      setSettingsTab('routing');
      setManualModel('');
      setManualCapabilities(['text']);
      setModelSelections({});
      setMessage({ tone: 'success', text: '模型已导入，可继续调整路由。' });
      refresh();
    },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '导入模型失败' }),
  });
  const routingMutation = useMutation({
    mutationFn: async () => {
      if (!settingsChannel) return;
      const invalid = routingDraft.find((row) => !row.capabilities?.length);
      if (invalid) throw new Error(`模型 ${invalid.upstream_model} 至少需要勾选一个能力`);
      await saveAiChannelDeployments(
        settingsChannel.id,
        routingDraft.map((row) => ({ ...row, capabilities: normalizeCapabilities(row.capabilities) })),
      );
    },
    onSuccess: () => { setMessage({ tone: 'success', text: '路由参数已保存。' }); refresh(); },
    onError: (error) => setMessage({ tone: 'error', text: error instanceof Error ? error.message : '保存路由参数失败' }),
  });

  const openChannelSettings = (channel: AiChannel) => {
    const latest = poolQuery.data?.channels.find((item) => item.id === channel.id) ?? channel;
    const deployments = Array.isArray(latest.deployments) ? latest.deployments : [];
    setSettingsChannel({ ...latest, deployments });
    setSettingsTab('models');
    setModelSearch('');
    setManualModel('');
    setManualCapabilities(['text']);
    setModelSelections({});
    setRoutingDraft(deployments.map((item) => ({ ...item, capabilities: normalizeCapabilities(item.capabilities) })));
    setConnectionForm({ name: latest.name, base_url: latest.base_url, credential: '' });
    discoveryMutation.reset();
    discoveryMutation.mutate(latest.id);
  };
  const handleCreate = (event: FormEvent) => {
    event.preventDefault();
    setMessage(null);
    setCreateError('');
    const normalizedName = form.name.trim().toLocaleLowerCase();
    const existing = poolQuery.data?.channels.find((channel) => channel.name.trim().toLocaleLowerCase() === normalizedName);
    if (existing) {
      setAddRowOpen(false);
      setCreateError('');
      setMessage({ tone: 'success', text: `“${existing.name}”已存在，已打开原渠道继续导入模型。` });
      openChannelSettings(existing);
      return;
    }
    createMutation.mutate({ ...form, name: form.name.trim(), base_url: form.base_url.trim(), credential: form.credential.trim() });
  };
  const openCreateDialog = () => {
    setForm(EMPTY_CHANNEL);
    setCreateError('');
    setAddRowOpen(true);
  };
  const patchRouting = (index: number, patch: Partial<AiDeployment>) => setRoutingDraft((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, ...patch } : row));

  const visibleModels = useMemo(() => {
    const models = [...(discoveryMutation.data?.models ?? [])];
    const keyword = modelSearch.trim().toLowerCase();
    const filtered = keyword ? models.filter((model) => `${model.id} ${model.owned_by}`.toLowerCase().includes(keyword)) : models;
    return filtered.sort((left, right) => left.id.localeCompare(right.id));
  }, [discoveryMutation.data?.models, modelSearch]);
  const manualReady = Boolean(manualModel.trim());
  const manualCapabilityMissing = manualReady && !manualCapabilities.length;
  const selectedCount = Object.values(modelSelections).filter(Boolean).length + (manualReady ? 1 : 0);
  const routingMissingCapability = routingDraft.some((row) => !row.capabilities?.length);

  if (poolQuery.isLoading) return <LoadingState text="正在加载 AI 渠道…" />;
  if (poolQuery.isError || !poolQuery.data) return <ErrorState message={poolQuery.error instanceof Error ? poolQuery.error.message : '加载 AI 渠道失败'} onRetry={() => void poolQuery.refetch()} />;

  const { channels, provider_presets: presets } = poolQuery.data;
  const healthyCount = channels.filter((channel) => channel.enabled && channel.status === 'healthy').length;
  const deploymentCount = channels.reduce((total, channel) => total + (channel.deployments?.length ?? 0), 0);
  const stats: Array<{ icon: LucideIcon; label: string; value: number | null | undefined; suffix?: string; decimals?: number }> = [
    { icon: BrainCircuit, label: '全部渠道', value: channels.length },
    { icon: ShieldCheck, label: '健康渠道', value: healthyCount },
    { icon: Zap, label: '部署数', value: deploymentCount },
    { icon: RotateCw, label: '近 30 天尝试', value: usageQuery.data?.attempts },
    { icon: Gauge, label: '调用成功率', value: usageQuery.data?.success_rate, suffix: '%', decimals: 1 },
  ];

  return <>
    <PageHeader title="AI 号池" />
    {message ? <div className={`notice notice-${message.tone}`}>{message.text}</div> : null}
    {!poolQuery.data.master_key_configured ? <div className="notice notice-warning ai-pool-warning"><TriangleAlert size={18} /><div><strong>号池主密钥尚未配置</strong><span>请先设置 AI_CHANNEL_MASTER_KEY，才能加密保存渠道 API Key。</span></div></div> : null}

    <div className="ai-pool-stats">
      {stats.map((item, index) => <motion.div className="fx-stat-card" key={item.label} initial={reducedMotion ? false : { opacity: 0, y: 12, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ type: 'spring', stiffness: 300, damping: 26, delay: index * 0.045 }}><span className="ai-stat-icon"><item.icon size={17} /></span><span>{item.label}</span><strong><AnimatedNumber value={item.value} suffix={item.suffix} decimals={item.decimals} /></strong></motion.div>)}
    </div>

    <Card title="渠道列表" subtitle="统一管理所有供应商渠道与模型部署，模型能力可在渠道设置中按部署调整。" actions={<div className="ai-pool-card-actions"><Button variant="secondary" size="sm" disabled={batchTestMutation.isPending || !channels.length} onClick={() => batchTestMutation.mutate()}><RotateCw className={batchTestMutation.isPending ? 'is-spinning' : ''} size={15} />{batchTestMutation.isPending ? '测试中…' : '测试全部渠道'}</Button><Button size="sm" onClick={openCreateDialog}><Plus size={15} /> 新增渠道</Button></div>}>
      <div className="channel-table"><div className="channel-table-head"><span>渠道</span><span>Base URL / API Key</span><span>模型与能力</span><span>状态</span><span>操作</span></div><div className="channel-table-body">{channels.map((channel, index) => {
        const deployments = channel.deployments ?? [];
        const testDeployment = deployments.find((item) => item.enabled);
        const status = channel.enabled ? channel.status : 'disabled';
        const testing = testMutation.isPending && testMutation.variables?.channel.id === channel.id;
        return <motion.article layout={!reducedMotion} key={channel.id} className={cn('channel-row channel-row-single-pool', !channel.enabled && 'is-disabled')} initial={reducedMotion ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: reducedMotion ? 0 : index * 0.035 }} whileHover={reducedMotion ? undefined : { y: -2, backgroundColor: '#fffaf5' }}>
          <div className="channel-identity" data-label="渠道"><span className="channel-provider-icon"><ProviderLogo provider={channel.provider_type} model={channel.deployments?.[0]?.upstream_model} size={20} /></span><span><strong>{channel.name}</strong><small>{presets[channel.provider_type]?.label ?? channel.provider_type}</small></span></div>
          <div className="channel-connection" data-label="连接信息"><span className="channel-endpoint" title={channel.base_url}>{channel.base_url}</span><span className="channel-key"><KeyRound size={13} />{channel.credential_masked ?? '未配置 API Key'}</span></div>
          <div className="channel-models" data-label="模型与能力">{deployments.length ? deployments.map((deployment) => <span className="channel-model-chip" key={deployment.id ?? deployment.upstream_model}><ProviderLogo provider={channel.provider_type} model={deployment.upstream_model} size={13} /><span className="channel-model-name">{deployment.upstream_model}</span><CapabilityTags capabilities={deployment.capabilities} /></span>) : <span className="channel-model-empty">尚未导入模型</span>}</div>
          <div className="channel-status" data-label="状态"><span className={cn('channel-status-label', `is-${status}`)}><StatusLight channel={channel} />{STATUS_LABELS[status]}</span><small>{channel.last_tested_at ? formatDateTime(channel.last_tested_at) : '尚未测试'}</small></div>
          <div className="channel-actions" data-label="操作"><Button variant="secondary" size="sm" disabled={!channel.has_credential || !testDeployment || testMutation.isPending} onClick={() => testDeployment && testMutation.mutate({ channel, deployment: testDeployment })}><RotateCw className={testing ? 'is-spinning' : ''} size={14} />{testing ? '测试中' : '测试'}</Button><Button variant="ghost" size="sm" onClick={() => openChannelSettings(channel)}><Settings2 size={14} />渠道设置</Button><Button variant="ghost" size="sm" disabled={toggleMutation.isPending} onClick={() => toggleMutation.mutate(channel)}><Power size={14} />{channel.enabled ? '停用' : '启用'}</Button><Button variant="danger" size="sm" onClick={() => setDeleteChannel(channel)}><Trash2 size={14} />删除</Button></div>
          {channel.last_error ? <div className="channel-error"><TriangleAlert size={13} /><span>{channel.last_error}</span></div> : null}
        </motion.article>;
      })}{!channels.length ? <div className="ai-pool-empty">当前还没有渠道，请先创建渠道。</div> : null}</div></div>
    </Card>

    <Card title="近 30 天渠道用量" subtitle="按实际成功调用统计 Token、模型能力与平均延迟。">
      <div className="table-wrap">
        <table className="table ai-usage-table">
          <thead>
            <tr>
              <th>渠道</th>
              <th>供应商</th>
              <th>模型与能力</th>
              <th>调用</th>
              <th>输入 Token</th>
              <th>输出 Token</th>
              <th>总 Token</th>
              <th>平均延迟</th>
            </tr>
          </thead>
          <tbody>
            {(usageQuery.data?.channels ?? []).map((item) => (
              <tr key={item.channel_id}>
                <td>
                  <span className="ai-usage-channel">
                    <ProviderLogo provider={item.provider_type} model={item.models?.[0]?.model_name} size={18} />
                    <strong>{item.channel_name}</strong>
                  </span>
                </td>
                <td>
                  <span className="ai-usage-provider">
                    <ProviderLogo provider={item.provider_type} model={item.models?.[0]?.model_name} size={16} />
                    <span>{presets[item.provider_type]?.label ?? item.provider_type}</span>
                  </span>
                </td>
                <td>
                  <div className="ai-usage-models">
                    {(item.models ?? []).length ? (item.models ?? []).map((model) => (
                      <span className="ai-usage-model" key={model.model_name}>
                        <ProviderLogo provider={item.provider_type} model={model.model_name} size={16} />
                        <span className="ai-usage-model-name" title={model.model_name}>{model.model_name}</span>
                        <CapabilityTags capabilities={model.capabilities} />
                      </span>
                    )) : <span className="ai-usage-empty-model">近 30 天暂无调用</span>}
                  </div>
                </td>
                <td>{item.calls}</td>
                <td>{item.prompt_tokens.toLocaleString()}</td>
                <td>{item.completion_tokens.toLocaleString()}</td>
                <td><strong>{item.total_tokens.toLocaleString()}</strong></td>
                <td>{item.average_latency_ms} ms</td>
              </tr>
            ))}
            {!(usageQuery.data?.channels ?? []).length ? (
              <tr><td colSpan={8} className="ai-usage-empty-cell">暂无渠道数据</td></tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </Card>

    <Dialog open={addRowOpen} title="新增渠道" onClose={() => { if (!createMutation.isPending) setAddRowOpen(false); }}>
      <form className="dialog-form channel-create-dialog" onSubmit={handleCreate}>
        <div className="channel-create-hero">
          <span className="channel-create-hero-icon"><Sparkles size={20} /></span>
          <div>
            <strong>接入新的 AI 供应商</strong>
            <span>保存连接配置后即可发现并导入模型能力。</span>
          </div>
        </div>
        {createError ? <div className="error-banner" role="alert">{createError}</div> : null}
        <div className="channel-create-fields">
          <div className="channel-field">
            <span className="channel-field-label"><Bot size={14} />供应商</span>
            <ProviderSelect
              value={form.provider_type}
              presets={presets}
              disabled={createMutation.isPending}
              onChange={(provider) => setForm({ ...form, provider_type: provider, base_url: presets[provider]?.base_url ?? '' })}
            />
          </div>
          <label className="channel-field">
            <span className="channel-field-label"><Tag size={14} />渠道名称</span>
            <span className="channel-input-shell">
              <span className="channel-input-icon"><Tag size={16} /></span>
              <input
                required
                className="channel-input"
                value={form.name}
                disabled={createMutation.isPending}
                placeholder="例如 DeepSeek 主渠道"
                onChange={(event) => setForm({ ...form, name: event.target.value })}
              />
            </span>
          </label>
          <label className="channel-field">
            <span className="channel-field-label"><Link2 size={14} />Base URL</span>
            <span className="channel-input-shell">
              <span className="channel-input-icon"><Link2 size={16} /></span>
              <input
                required
                inputMode="url"
                className="channel-input"
                value={form.base_url}
                disabled={createMutation.isPending}
                placeholder="https://api.example.com/v1"
                onChange={(event) => setForm({ ...form, base_url: event.target.value })}
              />
            </span>
            <span className="channel-field-hint">填写 OpenAI 兼容接口根地址，保存时会自动去掉末尾斜杠。</span>
          </label>
          <label className="channel-field">
            <span className="channel-field-label"><KeyRound size={14} />API Key</span>
            <span className="channel-input-shell">
              <span className="channel-input-icon"><KeyRound size={16} /></span>
              <input
                required
                type="password"
                autoComplete="new-password"
                className="channel-input"
                value={form.credential}
                disabled={createMutation.isPending}
                placeholder="sk-••••••••"
                onChange={(event) => setForm({ ...form, credential: event.target.value })}
              />
            </span>
            <span className="channel-field-hint">密钥会加密保存，页面只展示末尾四位。</span>
          </label>
        </div>
        <div className="dialog-actions channel-create-actions">
          <Button variant="secondary" disabled={createMutation.isPending} onClick={() => setAddRowOpen(false)}>取消</Button>
          <Button type="submit" disabled={createMutation.isPending}>
            {createMutation.isPending ? '保存中…' : '保存并发现模型'}
          </Button>
        </div>
      </form>
    </Dialog>

    <Dialog open={Boolean(settingsChannel)} wide title={`渠道设置 · ${settingsChannel?.name ?? ''}`} onClose={() => setSettingsChannel(null)}><div className="channel-settings-panel">
      {settingsChannel ? <div className="channel-settings-summary"><span className="channel-provider-icon"><ProviderLogo provider={settingsChannel.provider_type} size={22} /></span><span><strong>{settingsChannel.name}</strong><small>{presets[settingsChannel.provider_type]?.label} · {(settingsChannel.deployments ?? []).length} 个模型部署</small></span><span><small>Base URL</small><strong title={settingsChannel.base_url}>{settingsChannel.base_url}</strong></span><span><small>当前密钥</small><strong>{settingsChannel.credential_masked ?? '未配置'}</strong></span></div> : null}
      <div className="channel-settings-tabs" role="tablist" aria-label="渠道设置栏目">
        {([['models', '模型管理', CloudDownload], ['routing', '路由参数', Settings2], ['connection', '连接配置', KeyRound]] as const).map(([value, label, Icon]) => <button type="button" role="tab" aria-selected={settingsTab === value} className={settingsTab === value ? 'active' : ''} onClick={() => setSettingsTab(value)} key={value}><Icon size={15} />{label}</button>)}
      </div>
      {settingsTab === 'models' ? <div className="model-import-dialog channel-settings-content"><p>已合并上游实时发现与供应商官方目录。导入时会保留模型能力标签，同一渠道相同模型会自动去重。</p>
        {discoveryMutation.isPending ? <div className="model-discovery-state"><RotateCw className="is-spinning" size={20} />正在读取模型…</div> : discoveryMutation.isError ? <div className="notice notice-error">{discoveryMutation.error instanceof Error ? discoveryMutation.error.message : '读取模型失败'}<Button variant="secondary" size="sm" onClick={() => settingsChannel && discoveryMutation.mutate(settingsChannel.id)}>重试</Button></div> : <>
          {discoveryMutation.data?.warning ? <div className="model-catalog-note"><TriangleAlert size={15} /><span>{discoveryMutation.data.warning}</span></div> : null}
          <div className="model-import-toolbar"><label><Search size={15} /><input value={modelSearch} placeholder={`搜索 ${visibleModels.length} 个模型`} onChange={(event) => setModelSearch(event.target.value)} /></label><span>已选 {selectedCount} 个</span></div>
          <div className="model-import-list"><div className="model-import-head"><span>模型</span><span>能力</span><span>选择</span></div>{visibleModels.map((model: AiDiscoveredModel) => {
            const imported = routingDraft.some((item) => item.upstream_model === model.id);
            return <label className={cn('model-import-row', imported && 'is-imported')} key={model.id}><span className="model-import-name"><span className="model-provider-mark"><ProviderLogo provider={settingsChannel?.provider_type ?? ''} model={model.id} size={18} /></span><span><strong>{model.id}</strong><small>{model.source?.includes('catalog') ? '官方目录' : model.owned_by || '上游发现'}</small></span></span><span><CapabilityTags capabilities={model.capabilities} /></span><span><input type="checkbox" disabled={imported} checked={imported || Boolean(modelSelections[model.id])} onChange={(event) => setModelSelections({ ...modelSelections, [model.id]: event.target.checked })} />{imported ? '已导入' : '导入'}</span></label>;
          })}{!visibleModels.length ? <div className="ai-pool-empty">没有匹配的模型，可在下方手动填写。</div> : null}</div>
        </>}
        <section className="manual-model-panel">
          <div><strong>手动新增模型</strong><span>上游没有模型发现接口时，直接填写调用所需的模型标识，并选择模型能力。</span></div>
          <div className="manual-model-fields">
            <Field label="模型标识" optional><input value={manualModel} placeholder="例如 gpt-5-mini" onChange={(event) => setManualModel(event.target.value)} /></Field>
            <div className="field">
              <span className="field-label">模型能力 <span className="optional">至少一项</span></span>
              <div className="capability-options">{CAPABILITY_ORDER.map((capability) => {
                const checked = manualCapabilities.includes(capability);
                return <label className={cn('capability-option', `is-${capability}`, checked && 'is-checked')} key={capability}><input type="checkbox" checked={checked} onChange={(event) => setManualCapabilities((current) => toggleCapability(current, capability, event.target.checked))} /><span>{CAPABILITY_LABELS[capability]}</span></label>;
              })}</div>
              <span className="field-hint">手动新增时需同时填写模型标识并勾选至少一个能力。</span>
            </div>
          </div>
          {manualCapabilityMissing ? <div className="manual-model-hint">已填写模型标识，请至少勾选一个模型能力。</div> : null}
        </section>
        <div className="dialog-actions"><Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button><Button disabled={!selectedCount || manualCapabilityMissing || importMutation.isPending} onClick={() => importMutation.mutate()}><CloudDownload size={15} />{importMutation.isPending ? '导入中…' : `导入 ${selectedCount} 个模型`}</Button></div>
      </div> : null}
      {settingsTab === 'routing' ? (
        <div className="routing-dialog channel-settings-content">
          <p>优先级数值越小越先使用，同优先级按权重分流；失败后会按冷却时间自动切换下一模型。每个部署至少保留一个能力。</p>
          {routingDraft.length ? (
            <div className="routing-list">
              {routingDraft.map((row, index) => (
                <div className="routing-row" key={row.id ?? row.upstream_model}>
                  <div className="routing-row-head">
                    <div className="routing-model-block">
                      <span className="routing-field-label">模型</span>
                      <div className="routing-model">
                        <ProviderLogo provider={settingsChannel?.provider_type ?? ''} model={row.upstream_model} size={18} />
                        <strong title={row.upstream_model}>{row.upstream_model}</strong>
                      </div>
                    </div>
                    <div className="routing-capabilities">
                      <span className="routing-field-label">能力</span>
                      <div className="routing-capability-options">
                        {CAPABILITY_ORDER.map((capability) => {
                          const checked = row.capabilities?.includes(capability) ?? false;
                          return (
                            <label
                              className={cn('routing-capability-option', `is-${capability}`, checked && 'is-checked')}
                              key={capability}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(event) =>
                                  patchRouting(index, {
                                    capabilities: toggleCapability(row.capabilities, capability, event.target.checked),
                                  })
                                }
                              />
                              <span>{CAPABILITY_LABELS[capability]}</span>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                    <div className="routing-row-actions">
                      <label className="routing-enabled">
                        <span>启用</span>
                        <input
                          type="checkbox"
                          checked={row.enabled}
                          onChange={(event) => patchRouting(index, { enabled: event.target.checked })}
                        />
                      </label>
                      <button
                        type="button"
                        className="icon-button danger"
                        title="移除模型"
                        onClick={() => setRoutingDraft((rows) => rows.filter((_, rowIndex) => rowIndex !== index))}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                  <div className="routing-fields">
                    <label>
                      <span>优先级</span>
                      <input type="number" min="1" value={row.priority} onChange={(event) => patchRouting(index, { priority: Number(event.target.value) })} />
                    </label>
                    <label>
                      <span>权重</span>
                      <input type="number" min="1" value={row.weight} onChange={(event) => patchRouting(index, { weight: Number(event.target.value) })} />
                    </label>
                    <label>
                      <span>超时（秒）</span>
                      <input type="number" min="3" max="300" value={row.timeout_seconds} onChange={(event) => patchRouting(index, { timeout_seconds: Number(event.target.value) })} />
                    </label>
                    <label>
                      <span>月 Token 上限</span>
                      <input type="number" min="1" value={row.monthly_token_quota ?? ''} placeholder="不限" onChange={(event) => patchRouting(index, { monthly_token_quota: event.target.value ? Number(event.target.value) : null })} />
                    </label>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="ai-pool-empty">请先在“模型管理”中导入模型，再配置路由参数。</div>
          )}
          {routingMissingCapability ? <div className="notice notice-error routing-capability-warning">每个部署至少需要勾选一个能力，请补充后再保存。</div> : null}
          <div className="dialog-actions">
            <Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button>
            <Button disabled={!routingDraft.length || routingMissingCapability || routingMutation.isPending} onClick={() => routingMutation.mutate()}>
              {routingMutation.isPending ? '保存中…' : '保存路由参数'}
            </Button>
          </div>
        </div>
      ) : null}
      {settingsTab === 'connection' ? <div className="dialog-form channel-settings-content"><div className="credential-note"><KeyRound size={18} /><span>名称与 Base URL 可随时修改；新 API Key 留空会保留当前密钥，完整密钥不会出现在接口响应或日志中。</span></div><Field label="渠道名称"><input required value={connectionForm.name} placeholder="例如 主渠道" onChange={(event) => setConnectionForm({ ...connectionForm, name: event.target.value })} /></Field><Field label="Base URL" hint="填写 OpenAI 兼容接口的根地址，保存时会自动移除末尾斜杠。"><input required inputMode="url" value={connectionForm.base_url} placeholder="https://api.example.com/v1" onChange={(event) => setConnectionForm({ ...connectionForm, base_url: event.target.value })} /></Field><Field label="新 API Key" optional hint={`留空保留当前密钥 ${settingsChannel?.credential_masked ?? ''}`}><input type="password" autoComplete="new-password" value={connectionForm.credential} placeholder="不修改时请留空" onChange={(event) => setConnectionForm({ ...connectionForm, credential: event.target.value })} /></Field><div className="dialog-actions"><Button variant="secondary" onClick={() => setSettingsChannel(null)}>关闭</Button><Button disabled={!connectionForm.name.trim() || !connectionForm.base_url.trim() || connectionMutation.isPending} onClick={() => connectionMutation.mutate()}>{connectionMutation.isPending ? '保存中…' : '保存连接配置'}</Button></div></div> : null}
    </div></Dialog>

    <Dialog open={Boolean(deleteChannel)} title={`删除渠道 · ${deleteChannel?.name ?? ''}`} onClose={() => !deleteMutation.isPending && setDeleteChannel(null)}><div className="dialog-form"><div className="delete-channel-warning"><TriangleAlert size={20} /><div><strong>这会永久删除整条 API 渠道</strong><span>加密保存的 API Key，以及该渠道下的全部模型路由都会一并删除；历史用量记录仍会保留。</span></div></div>{deleteChannel ? <div className="delete-channel-summary"><ProviderLogo provider={deleteChannel.provider_type} size={20} /><span><strong>{deleteChannel.name}</strong><small>{presets[deleteChannel.provider_type]?.label} · {(deleteChannel.deployments ?? []).length} 个模型部署</small></span></div> : null}<div className="dialog-actions"><Button variant="secondary" disabled={deleteMutation.isPending} onClick={() => setDeleteChannel(null)}>取消</Button><Button variant="danger" disabled={deleteMutation.isPending} onClick={() => deleteChannel && deleteMutation.mutate(deleteChannel.id)}>{deleteMutation.isPending ? '删除中…' : '确认删除渠道'}</Button></div></div></Dialog>
  </>;
}
