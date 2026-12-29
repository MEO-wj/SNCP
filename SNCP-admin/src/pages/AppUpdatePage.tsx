// 应用更新：维护安卓 APK 发布配置，支持保存与撤销当前发布

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { fetchAppUpdate, revokeAppUpdate, saveAppUpdate } from '../api/admin';
import { Button, Card, ConfirmDialog, ErrorState, Field, LoadingState, PageHeader } from '../components/ui';
import { formatDateTime } from '../lib/format';
import type { AppUpdateConfig, SaveAppUpdatePayload } from '../types';

type FormState = {
  latestVersion: string;
  latestBuild: string;
  minSupportedBuild: string;
  forceUpdate: boolean;
  publishedAt: string;
  releaseNotesText: string;
  androidApkUrl: string;
  androidApkPath: string;
  androidDownloadName: string;
  iosUrl: string;
};

function toLocalInput(value?: string | null): string {
  if (!value) {
    return '';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  const pad = (num: number) => String(num).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formFromConfig(config: AppUpdateConfig): FormState {
  return {
    latestVersion: config.latest_version || '',
    latestBuild: config.latest_build > 0 ? String(config.latest_build) : '',
    minSupportedBuild: config.min_supported_build > 0 ? String(config.min_supported_build) : '',
    forceUpdate: Boolean(config.force_update),
    publishedAt: toLocalInput(config.published_at),
    releaseNotesText: (config.release_notes || []).join('\n'),
    androidApkUrl: config.android_apk_url || '',
    androidApkPath: config.android_apk_path || '',
    androidDownloadName: config.android_download_name || '',
    iosUrl: config.ios_url || '',
  };
}

function parseNonNegativeInt(value: string): number {
  const trimmed = value.trim();
  if (!trimmed) {
    return 0;
  }
  if (!/^\d+$/.test(trimmed)) {
    throw new Error('构建号必须是大于等于 0 的整数');
  }
  return Number(trimmed);
}

function buildPayload(form: FormState, fixedReleaseDir?: string | null): SaveAppUpdatePayload {
  let publishedAt: string | null = null;
  if (form.publishedAt.trim()) {
    const match = form.publishedAt.trim().match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})$/);
    if (!match) {
      throw new Error('发布时间格式不正确');
    }
    publishedAt = `${match[1]}T${match[2]}:00+08:00`;
  }
  return {
    latest_version: form.latestVersion.trim() || null,
    latest_build: parseNonNegativeInt(form.latestBuild),
    min_supported_build: parseNonNegativeInt(form.minSupportedBuild),
    force_update: form.forceUpdate,
    published_at: publishedAt,
    release_notes: form.releaseNotesText
      .replace(/\r/g, '')
      .split('\n')
      .slice(0, 3)
      .map((item) => item.trim())
      .filter(Boolean),
    android_apk_url: form.androidApkUrl.trim() || null,
    android_apk_path: fixedReleaseDir ? null : form.androidApkPath.trim() || null,
    android_download_name: form.androidDownloadName.trim() || null,
    ios_url: form.iosUrl.trim() || null,
  };
}

function validateForm(form: FormState) {
  if (!form.latestVersion.trim()) {
    throw new Error('请填写最新版本号');
  }
  const latestBuild = parseNonNegativeInt(form.latestBuild);
  if (latestBuild <= 0) {
    throw new Error('请填写大于 0 的最新构建号');
  }
  const minSupportedBuild = parseNonNegativeInt(form.minSupportedBuild);
  if (minSupportedBuild > latestBuild) {
    throw new Error('最低支持构建号不能大于最新构建号');
  }
  if (form.androidDownloadName.trim() && /[/\\]/.test(form.androidDownloadName.trim())) {
    throw new Error('下载文件名只需要填写文件名，不要包含目录路径');
  }
}

export default function AppUpdatePage() {
  const queryClient = useQueryClient();
  const [form, setForm] = useState<FormState | null>(null);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const [message, setMessage] = useState<{ tone: 'error' | 'success'; text: string } | null>(null);

  const { data, isLoading, isError, error: queryError, refetch } = useQuery({
    queryKey: ['app-update'],
    queryFn: fetchAppUpdate,
  });

  const syncForm = (config: AppUpdateConfig) => {
    setForm(formFromConfig(config));
  };

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['app-update'] });
  };

  const saveMutation = useMutation({
    mutationFn: (payload: SaveAppUpdatePayload) => saveAppUpdate(payload),
    onSuccess: (result) => {
      setMessage({ tone: 'success', text: '更新配置已保存。' });
      syncForm(result.config);
      invalidate();
    },
    onError: (err) => {
      setMessage({ tone: 'error', text: err instanceof Error ? err.message : '保存失败' });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: revokeAppUpdate,
    onSuccess: (result) => {
      setConfirmRevoke(false);
      setMessage({ tone: 'success', text: result.message || '已撤销本次更新。' });
      syncForm(result.config);
      invalidate();
    },
    onError: (err) => {
      setConfirmRevoke(false);
      setMessage({ tone: 'error', text: err instanceof Error ? err.message : '撤销失败' });
    },
  });

  const handleSave = (event: FormEvent) => {
    event.preventDefault();
    if (!form) {
      return;
    }
    setMessage(null);
    try {
      validateForm(form);
    } catch (err) {
      setMessage({ tone: 'error', text: err instanceof Error ? err.message : '表单校验失败' });
      return;
    }
    saveMutation.mutate(buildPayload(form, data?.config.android_release_dir ?? null));
  };

  if (isLoading) {
    return <LoadingState text="正在加载应用更新配置…" />;
  }
  if (isError || !data) {
    return <ErrorState message={queryError instanceof Error ? queryError.message : '加载应用更新配置失败'} onRetry={() => void refetch()} />;
  }

  const currentForm = form ?? formFromConfig(data.config);
  const resolved = data.resolved;

  return (
    <>
      <PageHeader title="应用更新" />

      {message ? (
        <div className={message.tone === 'error' ? 'error-banner' : 'success-banner'}>{message.text}</div>
      ) : null}

      <Card
        title="当前发布状态"
        actions={
          <>
            <Button variant="danger" disabled={revokeMutation.isPending || saveMutation.isPending} onClick={() => setConfirmRevoke(true)}>
              撤销本次更新
            </Button>
            <span className="badge badge-source" style={{ marginRight: 8 }}>
              配置来源：{data.config.source === 'database' ? '数据库' : '环境变量'}
            </span>
            {data.config.updated_at ? <span className="pill">更新于 {formatDateTime(data.config.updated_at)}</span> : null}
          </>
        }
      >
        <div className="detail-grid">
          <div className="detail-item">
            <div className="detail-item-label">最新版本</div>
            <div className="detail-item-value">{data.config.latest_version || '未配置'}</div>
          </div>
          <div className="detail-item">
            <div className="detail-item-label">最新构建号</div>
            <div className="detail-item-value">{data.config.latest_build || '—'}</div>
          </div>
          <div className="detail-item">
            <div className="detail-item-label">最低支持构建</div>
            <div className="detail-item-value">{data.config.min_supported_build || '—'}</div>
          </div>
          <div className="detail-item">
            <div className="detail-item-label">强制更新</div>
            <div className="detail-item-value">{data.config.force_update ? '是' : '否'}</div>
          </div>
          <div className="detail-item">
            <div className="detail-item-label">更新时间</div>
            <div className="detail-item-value">{formatDateTime(data.config.published_at)}</div>
          </div>
          <div className="detail-item">
            <div className="detail-item-label">下载方式</div>
            <div className="detail-item-value">
              {resolved.download_mode === 'hosted' ? '后端托管' : resolved.download_mode === 'redirect' ? '外部跳转' : resolved.message || '未就绪'}
            </div>
          </div>
        </div>
      </Card>

      <Card title="编辑发布配置" subtitle="保存后立即对用户端生效；如需回滚请使用「撤销本次更新」。">
        <form onSubmit={(e) => void handleSave(e)}>
          <div className="grid-2">
            <Field label="最新版本号">
              <input
                type="text"
                value={currentForm.latestVersion}
                placeholder="例如：1.4.1"
                onChange={(event) => setForm({ ...currentForm, latestVersion: event.target.value })}
              />
            </Field>
            <Field label="最新构建号">
              <input
                type="text"
                value={currentForm.latestBuild}
                placeholder="例如：101"
                onChange={(event) => setForm({ ...currentForm, latestBuild: event.target.value })}
              />
            </Field>
          </div>
          <div className="grid-2">
            <Field label="最低支持构建号" optional>
              <input
                type="text"
                value={currentForm.minSupportedBuild}
                placeholder="低于此构建必须升级"
                onChange={(event) => setForm({ ...currentForm, minSupportedBuild: event.target.value })}
              />
            </Field>
            <Field label="发布时间" optional>
              <input
                type="datetime-local"
                value={currentForm.publishedAt}
                onChange={(event) => setForm({ ...currentForm, publishedAt: event.target.value })}
              />
            </Field>
          </div>
          <Field label="更新说明" hint="最多 3 行。">
            <textarea
              value={currentForm.releaseNotesText}
              placeholder={'1.4.1 重大更新\n优化推荐页体验\n修复历史餐次统计'}
              onChange={(event) => {
                const value = event.target.value.replace(/\r/g, '').split('\n').slice(0, 3).join('\n');
                setForm({ ...currentForm, releaseNotesText: value });
              }}
            />
          </Field>
          <details className="fold" onInvalidCapture={event => { event.currentTarget.open = true; }}>
            <summary>下载配置</summary>
          <div className="grid-2">
            <Field label="安卓 APK 下载地址" optional hint="外部 HTTPS 下载链接。">
              <input
                type="url"
                value={currentForm.androidApkUrl}
                placeholder="https://download.example.com/sncp-v1.4.1.apk"
                onChange={(event) => setForm({ ...currentForm, androidApkUrl: event.target.value })}
              />
            </Field>
            <Field label="下载文件名" optional hint="仅填写文件名，不包含目录路径。">
              <input
                type="text"
                value={currentForm.androidDownloadName}
                placeholder="sncp-v1.4.1.apk"
                onChange={(event) => setForm({ ...currentForm, androidDownloadName: event.target.value })}
              />
            </Field>
          </div>
          <Field label="本地 APK 路径" optional hint="后端主机上的文件路径；配置了固定发布目录时可留空。">
            <input
              type="text"
              value={currentForm.androidApkPath}
              placeholder="backend/releases/sncp-v1.4.1.apk"
              onChange={(event) => setForm({ ...currentForm, androidApkPath: event.target.value })}
            />
          </Field>
          <Field label="iOS 商店链接" optional>
            <input
              type="url"
              value={currentForm.iosUrl}
              placeholder="https://apps.apple.com/app/idxxxxxxxxxx"
              onChange={(event) => setForm({ ...currentForm, iosUrl: event.target.value })}
            />
          </Field>
          </details>
          <label className="checkbox-row" style={{ marginBottom: 16 }}>
            <input
              type="checkbox"
              checked={currentForm.forceUpdate}
              onChange={(event) => setForm({ ...currentForm, forceUpdate: event.target.checked })}
            />
            强制更新（低于最低支持构建的用户必须升级）
          </label>
          <div className="dialog-actions">
            <Button type="submit" disabled={!form || saveMutation.isPending || revokeMutation.isPending}>
              {saveMutation.isPending ? '保存中…' : '保存配置'}
            </Button>
          </div>
        </form>
      </Card>

      <ConfirmDialog
        open={confirmRevoke}
        title="撤销本次更新"
        message="确认撤销当前发布？撤销后用户端不再弹出安装包升级提示。"
        confirmText="确认撤销"
        loading={revokeMutation.isPending}
        onConfirm={() => revokeMutation.mutate()}
        onCancel={() => setConfirmRevoke(false)}
      />
    </>
  );
}
