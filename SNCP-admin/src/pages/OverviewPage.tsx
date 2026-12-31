// 运营总览：核心指标、本地 AI 用量、调用趋势与最近活跃用户

import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import {
  ArrowUpRight,
  BrainCircuit,
  Database,
  ScanLine,
  type LucideIcon,
} from 'lucide-react';
import { motion, useReducedMotion } from 'motion/react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, Brush, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { fetchOverview } from '../api/admin';
import { AnimatedNumber, Card, EmptyState, ErrorState, LoadingState, PageHeader, ProviderLogo, RoleBadge, UserAvatar } from '../components/ui';
import { formatCompact, formatDateTime, formatToken } from '../lib/format';
import type { AiModelUsage, OverviewSnapshot, TokenStats } from '../types';

type Metric = {
  key: keyof OverviewSnapshot['summary'];
  label: string;
  hint: string;
};

const METRICS: Metric[] = [
  { key: 'total_users', label: '用户总数', hint: '全部注册账户' },
  { key: 'active_users_30d', label: '近 30 天活跃', hint: '登录、记餐或调用 AI' },
  { key: 'daily_active_users', label: '今日日活', hint: '今日触达应用的用户' },
  { key: 'ai_calls_today', label: '今日 AI 调用', hint: '识图、分析与推荐' },
  { key: 'ai_calls_total', label: '累计 AI 调用', hint: '全部历史调用次数' },
];

const TEXT_MODEL_COLORS = ['#ffdd82', '#d1ab66', '#b6916c', '#d49169', '#f6c98d', '#976749'];
const IMAGE_MODEL_COLORS = ['#abb79a', '#62796a', '#87aca5', '#8496ac', '#aab9c8', '#35677f'];
const EMBEDDING_MODEL_COLORS = ['#c2acd4', '#9477ad', '#b69bb5', '#9fa9c9', '#d5bddb', '#755d8c'];
const MODEL_COLORS: Record<AiModelUsage['model_kind'], string[]> = {
  text: TEXT_MODEL_COLORS,
  image: IMAGE_MODEL_COLORS,
  embedding: EMBEDDING_MODEL_COLORS,
};
const TREND_COLORS = ['#eabe56', '#98a78b', '#bb8063', '#9582a5', '#7298a1', '#b39a78'];

type TrendMetric = 'calls' | 'tokens';
type TrendStyle = 'bar' | 'line';
type TrendScope = 'all' | 'text' | 'image' | 'embedding';
type TrendRange = 7 | 30 | 'all';
type TrendDatum = { key: string; label: string; [key: string]: string | number };
type TrendSeries = {
  key: string;
  name: string;
  provider: string;
  kind: 'text' | 'image' | 'embedding';
  color: string;
  total: number;
};

function exactNumber(value: number): string {
  return Math.max(0, Math.round(value)).toLocaleString('zh-CN');
}

function ModelDonutTooltip({ active, payload }: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: AiModelUsage & { share: number } }>;
}) {
  const model = payload?.[0]?.payload;
  if (!active || !model) return null;
  return (
    <div className="usage-tooltip">
      <div className="usage-tooltip-title"><ProviderLogo provider={model.provider} size={17} /><strong>{model.model_name}</strong></div>
      <div><span>Token</span><strong>{exactNumber(model.token_total)}</strong></div>
      <div><span>占比</span><strong>{model.share.toFixed(1)}%</strong></div>
      <div><span>调用次数</span><strong>{exactNumber(model.call_total)}</strong></div>
      <div><span>输入 / 输出</span><strong>{exactNumber(model.prompt_tokens)} / {exactNumber(model.completion_tokens)}</strong></div>
    </div>
  );
}

function TrendTooltip({ active, label, payload, metric }: {
  active?: boolean;
  label?: string;
  payload?: ReadonlyArray<{ name?: string; value?: string | number; color?: string }>;
  metric: TrendMetric;
}) {
  const rows = (payload ?? []).filter((item) => Number(item.value || 0) > 0);
  if (!active || !rows.length) return null;
  return (
    <div className="usage-tooltip trend-tooltip">
      <strong className="trend-tooltip-date">{label}</strong>
      {rows.map((item) => (
        <div key={item.name}>
          <span><i style={{ background: item.color }} />{item.name}</span>
          <strong>{exactNumber(Number(item.value || 0))}{metric === 'tokens' ? ' Token' : ' 次'}</strong>
        </div>
      ))}
    </div>
  );
}

function TokenCard({
  title,
  subtitle,
  token,
  icon: Icon,
}: {
  title: string;
  subtitle: string;
  token: TokenStats;
  icon: LucideIcon;
}) {
  const reducedMotion = useReducedMotion();
  const palette = MODEL_COLORS[token.models[0]?.model_kind ?? 'text'];
  const tokenTotal = token.models.reduce((sum, model) => sum + model.token_total, 0);
  const chartModels = token.models
    .filter((model) => model.token_total > 0)
    .map((model, index) => ({
      ...model,
      share: tokenTotal > 0 ? (model.token_total / tokenTotal) * 100 : 0,
      color: palette[index % palette.length],
    }));
  return (
    <Card
      title={title}
      subtitle={subtitle}
    >
      <div className="overview-route-strip">
        <span className="overview-route-label"><Icon size={14} />当前路由</span>
        <div className="overview-route-models">
          {token.routing_models.length ? token.routing_models.map((route, index) => (
            <span className={`model-pill route-model-pill ${index === 0 ? 'is-primary' : ''}`} title={`${route.channel_name} · 优先级 ${route.priority} · 权重 ${route.weight}`} key={`${route.channel_id}-${route.upstream_model}`}>
              <ProviderLogo provider={route.provider_type} size={14} />
              {route.upstream_model}
              {route.status === 'cooldown' ? <em>冷却中</em> : null}
            </span>
          )) : <span className="overview-route-empty">尚未配置可用模型</span>}
        </div>
        <Link className="overview-route-link" to="/ai-pool">管理路由 <ArrowUpRight size={13} /></Link>
      </div>
      <div className="model-usage-layout">
        <div className="model-donut-wrap">
          {chartModels.length ? (
            <>
              <ResponsiveContainer width="100%" height={218}>
                <PieChart>
                  <Pie
                    data={chartModels}
                    dataKey="token_total"
                    nameKey="model_name"
                    cx="50%"
                    cy="50%"
                    innerRadius={64}
                    outerRadius={88}
                    paddingAngle={3}
                    cornerRadius={6}
                    stroke="transparent"
                    isAnimationActive={!reducedMotion}
                    animationDuration={480}
                  >
                    {chartModels.map((model) => <Cell key={model.model_key} fill={model.color} />)}
                  </Pie>
                  <Tooltip
                    content={<ModelDonutTooltip />}
                    position={{ x: 8, y: 8 }}
                    wrapperStyle={{ zIndex: 30, pointerEvents: 'none' }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="donut-center">
                <span>累计 Token</span>
                <strong><AnimatedNumber value={tokenTotal} formatter={formatToken} /></strong>
                <small><AnimatedNumber value={token.call_total} formatter={exactNumber} /> 次调用</small>
              </div>
            </>
          ) : (
            <div className="donut-empty"><span /><strong>暂无 Token</strong><small>调用后自动统计</small></div>
          )}
        </div>
        <div className="model-usage-legend">
          {chartModels.length ? chartModels.map((model) => (
            <div className="model-usage-row" key={model.model_key}>
              <i style={{ background: model.color }} />
              <ProviderLogo provider={model.provider} size={18} />
              <span><strong title={model.model_name}>{model.model_name}</strong><small>{exactNumber(model.call_total)} 次调用</small></span>
              <span className="model-usage-number"><strong>{formatToken(model.token_total)}</strong><small>{model.share.toFixed(1)}%</small></span>
            </div>
          )) : <div className="model-usage-empty">当前还没有可计算占比的模型用量。</div>}
        </div>
      </div>
      <div className="usage-footnote">仅使用模型响应中实际返回的 Token，不代表供应商账户余额。</div>
    </Card>
  );
}

export default function OverviewPage() {
  const reducedMotion = useReducedMotion();
  const [trendMetric, setTrendMetric] = useState<TrendMetric>('calls');
  const [trendStyle, setTrendStyle] = useState<TrendStyle>('bar');
  const [trendScope, setTrendScope] = useState<TrendScope>('all');
  const [trendRange, setTrendRange] = useState<TrendRange>(7);
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['overview', trendRange],
    queryFn: () => fetchOverview(trendRange === 'all' ? 0 : trendRange, 10),
    placeholderData: (previous) => previous,
  });
  const trend = useMemo(() => {
    const points = data?.daily_model_usage ?? [];
    const totals = new Map<string, Omit<TrendSeries, 'color'>>();
    points.forEach((point) => point.models.forEach((model) => {
      if (trendScope !== 'all' && model.model_kind !== trendScope) return;
      const value = trendMetric === 'calls' ? model.call_count : model.token_total;
      if (value <= 0) return;
      const current = totals.get(model.model_key);
      totals.set(model.model_key, {
        key: model.model_key,
        name: model.model_name,
        provider: model.provider,
        kind: model.model_kind,
        total: (current?.total ?? 0) + value,
      });
    }));
    const series: TrendSeries[] = [...totals.values()]
      .sort((left, right) => right.total - left.total || left.name.localeCompare(right.name))
      .map((item, index) => ({ ...item, color: TREND_COLORS[index % TREND_COLORS.length] }));
    const rows: TrendDatum[] = points.map((point) => {
      const row: TrendDatum = { key: point.key, label: point.label };
      series.forEach((item) => { row[item.key] = 0; });
      point.models.forEach((model) => {
        if (totals.has(model.model_key)) {
          row[model.model_key] = trendMetric === 'calls' ? model.call_count : model.token_total;
        }
      });
      return row;
    });
    return { rows, series };
  }, [data, trendMetric, trendScope]);

  if (isLoading) {
    return <LoadingState text="正在汇总运营数据…" />;
  }
  if (isError || !data) {
    return <ErrorState message={error instanceof Error ? error.message : '加载后台数据失败'} onRetry={() => void refetch()} />;
  }

  const distribution = [
    { name: '文本模型', value: data.tokens.text.call_today, color: '#ffdf88' },
    { name: '图像模型', value: data.tokens.image.call_today, color: '#b3b99e' },
    { name: '向量模型', value: data.tokens.embedding.call_today, color: '#c2acd4' },
  ];
  const total = distribution.reduce((sum, item) => sum + item.value, 0);

  return (
    <>
      <PageHeader title="运营总览" />
      <div className="metric-grid">
        {METRICS.map((metric, index) => (
          <motion.div key={metric.key} title={metric.hint} className="metric-card"
            initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
            transition={{ duration: .3, delay: index * .045 }}>
            {metric.label}
            <strong><AnimatedNumber value={data.summary[metric.key]} formatter={exactNumber} /></strong>
          </motion.div>
        ))}
      </div>

      <div className="chart-pair">
        <Card
          title="模型用量趋势"
          subtitle={`${trendRange === 'all' ? '全部历史' : `最近 ${trendRange} 天`}按实际模型拆分，可切换调用次数与 Token 消耗。`}
          actions={
            <div className="trend-controls">
              <div className="segmented-control" role="group" aria-label="时间范围">
                {([[7, '近 7 天'], [30, '近 30 天'], ['all', '全部历史']] as const).map(([value, label]) => <button type="button" className={trendRange === value ? 'active' : ''} onClick={() => setTrendRange(value)} key={value}>{label}</button>)}
              </div>
              <div className="segmented-control" role="group" aria-label="模型范围">
                {([['all', '全部'], ['text', '文本'], ['image', '视觉'], ['embedding', '向量']] as const).map(([value, label]) => <button type="button" className={trendScope === value ? 'active' : ''} onClick={() => setTrendScope(value)} key={value}>{label}</button>)}
              </div>
              <div className="segmented-control" role="group" aria-label="统计指标">
                <button type="button" className={trendMetric === 'calls' ? 'active' : ''} onClick={() => setTrendMetric('calls')}>调用次数</button>
                <button type="button" className={trendMetric === 'tokens' ? 'active' : ''} onClick={() => setTrendMetric('tokens')}>Token 消耗</button>
              </div>
              <div className="segmented-control" role="group" aria-label="图表类型">
                <button type="button" className={trendStyle === 'bar' ? 'active' : ''} onClick={() => setTrendStyle('bar')}>柱状图</button>
                <button type="button" className={trendStyle === 'line' ? 'active' : ''} onClick={() => setTrendStyle('line')}>趋势图</button>
              </div>
            </div>
          }
        >
          {!trend.series.length ? <EmptyState text={trendMetric === 'tokens' ? '该范围暂无供应商返回的 Token 数据。' : '该范围暂无模型调用记录。'} /> : <>
            <div key={trendStyle + trendMetric + trendScope + trendRange} className="chart-container model-trend-chart">
              <ResponsiveContainer width="100%" height={trendRange === 'all' ? 256 : 205}>
                {trendStyle === 'bar' ? (
                  <BarChart data={trend.rows} margin={{ top: 12, right: 8, left: -10, bottom: trendRange === 'all' ? 8 : 0 }} barCategoryGap="32%">
                    <CartesianGrid strokeDasharray="4 5" vertical={false} stroke="#E7E2DD" />
                    <XAxis dataKey="label" tick={trendRange === 'all' ? false : { fontSize: 11, fill: '#827A75' }} axisLine={false} tickLine={false} minTickGap={24} />
                    <YAxis allowDecimals={false} tickFormatter={trendMetric === 'tokens' ? formatToken : formatCompact} tick={{ fontSize: 11, fill: '#827A75' }} axisLine={false} tickLine={false} />
                    <Tooltip cursor={{ fill: 'rgba(237, 187, 67, 0.1)' }} content={<TrendTooltip metric={trendMetric} />} />
                    {trend.series.map((item) => <Bar key={item.key} dataKey={item.key} name={item.name} stackId="models" fill={item.color} radius={[3, 3, 0, 0]} isAnimationActive={!reducedMotion} animationDuration={480} />)}
                    {trendRange === 'all' ? <Brush className="history-range-brush" dataKey="label" height={30} travellerWidth={12} gap={1} stroke="#b19554" fill="#F3EFEB" tickFormatter={() => ''} /> : null}
                  </BarChart>
                ) : (
                  <LineChart data={trend.rows} margin={{ top: 12, right: 10, left: -10, bottom: trendRange === 'all' ? 8 : 0 }}>
                    <CartesianGrid strokeDasharray="4 5" vertical={false} stroke="#E7E2DD" />
                    <XAxis dataKey="label" tick={trendRange === 'all' ? false : { fontSize: 11, fill: '#827A75' }} axisLine={false} tickLine={false} minTickGap={24} />
                    <YAxis allowDecimals={false} tickFormatter={trendMetric === 'tokens' ? formatToken : formatCompact} tick={{ fontSize: 11, fill: '#827A75' }} axisLine={false} tickLine={false} />
                    <Tooltip content={<TrendTooltip metric={trendMetric} />} />
                    {trend.series.map((item) => <Line key={item.key} type="monotone" dataKey={item.key} name={item.name} stroke={item.color} strokeWidth={2.2} dot={{ r: 3, strokeWidth: 2, fill: '#fff' }} activeDot={{ r: 5 }} connectNulls isAnimationActive={!reducedMotion} animationDuration={480} />)}
                    {trendRange === 'all' ? <Brush className="history-range-brush" dataKey="label" height={30} travellerWidth={12} gap={1} stroke="#b19554" fill="#F3EFEB" tickFormatter={() => ''} /> : null}
                  </LineChart>
                )}
              </ResponsiveContainer>
            </div>
            <div className="model-series-legend">
              {trend.series.map((item) => <span key={item.key}><i style={{ background: item.color }} /><ProviderLogo provider={item.provider} size={15} /><strong>{item.name}</strong><small>{formatCompact(item.total)}{trendMetric === 'tokens' ? ' Token' : ' 次'}</small></span>)}
            </div>
          </>}
        </Card>

        <Card title="今日用量分布">
          <div className="today-ring">
            {total > 0 && <ResponsiveContainer width="100%" height={202}>
              <PieChart>
                <Pie data={distribution} dataKey="value" nameKey="name" innerRadius={65} outerRadius={92}
                  startAngle={90} endAngle={-270} stroke="#24221c" isAnimationActive={!reducedMotion} animationDuration={540}>
                  {distribution.map(item => <Cell key={item.name} fill={item.color} />)}
                </Pie>
              </PieChart>
            </ResponsiveContainer>}
            <div><strong><AnimatedNumber value={total} /></strong>次调用</div>
          </div>
          {distribution.map(item => <div key={item.name} className="today-label">
            <i style={{background: item.color}} />{item.name}<strong>{exactNumber(item.value)}</strong>
          </div>)}
        </Card>
      </div>

      <Card
        title="最近活跃用户"
        subtitle={`按活跃度展示最近 ${data.users.length} 位用户。`}
        actions={
          <Link className="card-link" to="/users">
            查看全部
            <ArrowUpRight size={15} />
          </Link>
        }
      >
        {data.users.length === 0 ? (
          <EmptyState text="还没有用户数据，后续有登录和使用后会逐步累积。" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>用户</th>
                  <th>角色</th>
                  <th>记餐</th>
                  <th>AI 调用</th>
                  <th>最近活跃</th>
                </tr>
              </thead>
              <tbody>
                {data.users.map((user) => (
                  <tr key={user.id}>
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
                    <td>{user.meal_count}</td>
                    <td>{user.ai_call_count}</td>
                    <td>{formatDateTime(user.last_active_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <div className="grid-2 quota-grid">
        <TokenCard
          title="文本模型用量"
          subtitle="营养分析、食谱推荐等文本能力"
          token={data.tokens.text}
          icon={BrainCircuit}
        />
        <TokenCard
          title="图像模型用量"
          subtitle="识图与图片食谱解析等视觉能力"
          token={data.tokens.image}
          icon={ScanLine}
        />
        <TokenCard
          title="向量模型用量"
          subtitle="向量检索与食谱入库等向量能力"
          token={data.tokens.embedding}
          icon={Database}
        />
      </div>

    </>
  );
}
