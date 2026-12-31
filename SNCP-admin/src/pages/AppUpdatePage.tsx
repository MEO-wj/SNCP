import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Check, CloudUpload, Copy, FileBox, Folder, Link2, Package, Send, Settings2, Undo2 } from 'lucide-react';
import { fetchAppUpdate, revokeAppUpdate, saveAppUpdate } from '../api/admin';
import { apiUrl } from '../api/client';
import { publishHbc, revokeHbc, uploadUpdate } from '../api/updateUpload';
import { Button, Card, ConfirmDialog, ErrorState, Field, LoadingState, PageHeader } from '../components/ui';
import { formatDateTime } from '../lib/format';
import type { AppUpdateResponse, UpdateFile } from '../types';
import './app-update.css';

function absoluteUrl(path: string) {
  return new URL(path.startsWith('/') ? apiUrl(path) : path, window.location.href).href;
}

function CopyValue({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      input.current?.select();
    }
  }
  return <div className="release-value">
    {label === '文件路径' ? <Folder size={17} /> : <Link2 size={17} />}
    <span>{label}</span>
    <input ref={input} aria-label={label} readOnly value={value} title={value} onFocus={e => e.target.select()} />
    <button type="button" aria-label={'复制' + label} onClick={copy}>
      {copied ? <Check size={17} /> : <Copy size={17} />}
    </button>
  </div>;
}

function ReleaseEditor({ data }: { data: AppUpdateResponse }) {
  const client = useQueryClient();
  const { config, resolved, hbc } = data;
  const [file, setFile] = useState<UpdateFile>();
  const [transfer, setTransfer] = useState<{ file: File; percent: number }>();
  const [drag, setDrag] = useState(false);
  const [revoke, setRevoke] = useState<'apk' | 'hbc'>();
  const [notice, setNotice] = useState<{ error?: boolean; text: string }>();
  const picker = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const hot = file?.kind === 'hbc';
  const editing = !file && resolved.update_enabled;
  const download = file?.url || resolved.download_url;
  const url = download && absoluteUrl(download);
  const path = file?.path || config.android_apk_path ||
    (config.android_download_name && config.android_release_dir ? config.android_release_dir + '/' + config.android_download_name : '');
  const action = useMutation({
    mutationFn: async (run: () => Promise<unknown>) => { await run(); },
    onSuccess: async () => {
      setNotice({ text: revoke ? '已撤销发布' : hot ? 'HBC 已发布，APK 发布配置保持不变' : editing ? '发布设置已保存' : 'APK 已发布' });
      setRevoke(undefined);
      setFile(undefined);
      await client.invalidateQueries({ queryKey: ['app-update'] });
    },
    onError: err => {
      setRevoke(undefined);
      setNotice({ error: true, text: err.message });
    },
  });
  const busy = !!transfer || action.isPending;

  async function upload(selected?: File) {
    if (!selected || controller.current || action.isPending) return;
    if (!/\.(apk|hbc)$/i.test(selected.name) || !selected.size || selected.size > 512 * 1024 ** 2) {
      setNotice({ error: true, text: '请选择非空且不超过 512 MB 的 APK 或 HBC 文件' });
      return;
    }
    const task = new AbortController();
    controller.current = task;
    setNotice(undefined);
    setFile(undefined);
    const progress = (percent: number) => setTransfer({ file: selected, percent });
    progress(0);
    try {
      const result = await uploadUpdate(selected, task.signal, progress);
      if (!task.signal.aborted) setFile(result);
    } catch (err) {
      setNotice(task.signal.aborted ? { text: '已取消上传' } :
        { error: true, text: err instanceof Error ? err.message : '上传失败' });
    } finally {
      controller.current = null;
      setTransfer(undefined);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const read = (key: string) => String(fields.get(key) || '').trim();
    const notes = read('notes');
    setNotice(undefined);
    if (hot) {
      action.mutate(() => publishHbc({ name: file.name, digest: file.digest, runtime: read('runtime'), notes }));
      return;
    }
    const lines = notes.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    if (lines.length > 3) {
      setNotice({ error: true, text: 'APK 更新说明最多填写 3 行' });
      return;
    }
    action.mutate(() => saveAppUpdate({
      digest: file?.digest, name: file?.name,
      latest_version: read('version'), latest_build: Number(read('build')),
      min_supported_build: Number(read('min')), force_update: fields.has('force'),
      release_notes: lines,
    }));
  }

  const active = transfer?.file || file;
  return <>
    <Card>
      <div className="release-status">
        <Package size={20} /><strong>Android 整包</strong>
        {resolved.update_enabled ? <>
          <b>{config.latest_version}</b><span>Build {config.latest_build}</span>
          <span>{config.force_update ? '强制更新' : '推荐更新'}</span>
          <time>{formatDateTime(config.published_at)}</time>
        </> : <span>尚未发布</span>}
        <Button variant="secondary" size="sm" disabled={busy || !config.latest_build} onClick={() => setRevoke('apk')}>
          <Undo2 size={15} />撤销发布
        </Button>
      </div>
      {hbc && <div className="release-status">
        <FileBox size={20} /><strong>HBC 热更新</strong><b>{hbc.runtime}</b>
        <span>{hbc.signed ? '已签名' : '仅文件下载'}</span>
        <a href={absoluteUrl(hbc.url)}>{hbc.name}</a><time>{formatDateTime(hbc.published_at)}</time>
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => setRevoke('hbc')}>撤销热更新</Button>
      </div>}
      {hbc?.notes && <p className="release-notes">{hbc.notes}</p>}
    </Card>
    {notice && <div role="status" className={notice.error ? 'error-banner' : 'success-banner'}>{notice.text}</div>}
    <div className="release-columns">
      <Card>
        <h2><CloudUpload size={22} />上传更新文件</h2>
        <input ref={picker} type="file" hidden accept=".apk,.hbc" onChange={event => {
          void upload(event.target.files?.[0]);
          event.target.value = '';
        }} />
        <button type="button" disabled={busy} className={'release-drop' + (drag ? ' dragging' : '')}
          onClick={() => picker.current?.click()}
          onDragOver={e => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={e => {
            e.preventDefault();
            setDrag(false);
            if (e.dataTransfer.files.length !== 1) setNotice({ error: true, text: '每次请选择一个文件' });
            else void upload(e.dataTransfer.files[0]);
          }}>
          <CloudUpload size={49} strokeWidth={1.6} />
          <strong>拖拽文件到此处，或点击选择文件</strong>
          <span><b>APK</b> <b>HBC</b></span>
          <small>单个文件最大 512 MB，上传后需确认发布</small>
        </button>
        {active && <div className="release-transfer" role="status">
          <FileBox size={29} />
          <div><strong>{active.name}</strong>
            <small>{(active.size / 1024 ** 2).toFixed(2)} MB · {transfer ?
              (transfer.percent === 100 ? '服务器校验中' : '已上传 ' + transfer.percent + '%') : '上传完成，待发布'}</small>
            <progress aria-label="上传进度" max="100" value={transfer?.percent ?? 100} />
          </div>
          <Button size="sm" variant="ghost" disabled={action.isPending}
            onClick={() => transfer ? controller.current?.abort() : setFile(undefined)}>{transfer ? '取消' : '移除'}</Button>
        </div>}
        {!transfer && <div className="release-links">
          <small>{file ? '发布后下载地址生效' : '当前 APK 文件'}</small>
          <CopyValue label="文件路径" value={path || config.android_release_dir || '未配置'} />
          {url && <CopyValue label="下载地址" value={url} />}
        </div>}
      </Card>
      <Card>
        <h2><Settings2 size={22} />发布设置 <span className="pill">{hot ? 'HBC 热更新' : 'APK 整包'}</span></h2>
        <form key={file?.digest || config.updated_at || 'current'} onSubmit={save}>
          <fieldset disabled={busy || (!file && !editing)}>
            {hot ? <>
              <Field label="运行时版本" hint="请从目标 APK 的构建记录复制 runtimeVersion。">
                <input type="text" required name="runtime" pattern="[A-Za-z0-9._+\-]{1,128}" placeholder="runtimeVersion" />
              </Field>
              <p className="release-hint">Hermes 字节码版本 {file.bytecode}。单个 HBC 仅适用于静态资源未变的版本。{file.signing ? '仅接入 OTA 且运行时匹配的 APK 可获取签名清单。' : '未配置 OTA 签名，仅提供文件下载。'}</p>
            </> : <>
              <div className="grid-2">
                <Field label="版本号"><input type="text" required name="version" placeholder="1.5.0" readOnly={editing || file?.verified}
                  defaultValue={file ? file.version : config.latest_version || ''} /></Field>
                <Field label="构建号"><input type="number" required min={1} name="build" placeholder="110" readOnly={editing || file?.verified}
                  defaultValue={file ? file.build : config.latest_build || ''} /></Field>
              </div>
              {file && <small className="release-source">{file.verified ? '已从 APK 清单读取版本，签名验证通过' : '未安装 Android 解析工具，请核对版本、构建号和签名'}</small>}
              <Field label="最低支持构建号" hint="低于此构建号的用户必须升级，填 0 不限制。">
                <input type="number" name="min" min={0} defaultValue={config.min_supported_build} />
              </Field>
              <label className="checkbox-row"><input type="checkbox" name="force" defaultChecked={editing && config.force_update} />所有旧版本强制更新</label>
            </>}
            <Field label={hot ? '发布备注' : '更新说明'} optional>
              <textarea name="notes" rows={4} maxLength={500} defaultValue={editing ? config.release_notes.join('\n') : ''}
                placeholder={hot ? '记录本次热更新内容' : '每行一条，最多 3 行'} />
            </Field>
            <Button type="submit"><Send size={17} />{action.isPending ? '处理中…' : hot ? '发布 HBC' : editing ? '保存当前设置' : '发布 APK'}</Button>
          </fieldset>
        </form>
      </Card>
    </div>
    <ConfirmDialog open={!!revoke} title="撤销发布" message={revoke === 'hbc' ? '停止发布当前 HBC。已签名的资源仍可下载，已加载的代码不会回退。' : '停止向旧版用户提示升级，已安装的版本不会回退。'}
      loading={action.isPending} onCancel={() => setRevoke(undefined)} onConfirm={() => action.mutate(revoke === 'hbc' ? revokeHbc : revokeAppUpdate)} />
  </>;
}

export default function AppUpdatePage() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['app-update'], queryFn: fetchAppUpdate });
  if (isLoading) return <LoadingState text="正在加载应用更新配置…" />;
  if (!data) return <ErrorState message={error?.message || '加载失败'} onRetry={() => void refetch()} />;
  return <><PageHeader title="应用更新" /><ReleaseEditor data={data} /></>;
}
