import { requireOptionalNativeModule } from 'expo';
import * as FileSystem from 'expo-file-system/legacy';
import { useEffect, useRef, useState } from 'react';
import { AppState, Platform } from 'react-native';

import type { AndroidUpdateCheckResult } from '@/services/update';

type Installer = {
  canInstall(): Promise<boolean>;
  openSettings(): Promise<void>;
  install(filename: string, build: number): Promise<'invalid' | 'permission' | 'opened'>;
};
const installer = Platform.OS === 'android' ? requireOptionalNativeModule<Installer>('SncpInstaller') : null;
type Phase = 'idle' | 'downloading' | 'checking' | 'permission' | 'ready' | 'error';
type Progress = { written: number; total: number };
const empty = { written: 0, total: 0 };

async function remove(filename: string) {
  await FileSystem.deleteAsync(FileSystem.cacheDirectory + filename, { idempotent: true }).catch(() => {});
}

export function useApkUpdate(update: AndroidUpdateCheckResult) {
  const [phase, setPhase] = useState<Phase>('idle');
  const [progress, setProgress] = useState<Progress>(empty);
  const [error, setError] = useState('');
  const transfer = useRef<FileSystem.DownloadResumable | null>(null);
  const saved = useRef('');
  const working = useRef<symbol | null>(null);
  const mounted = useRef(true);
  const awaitingPermission = useRef(false);

  function cancel() {
    const task = transfer.current;
    if (!task) return;
    transfer.current = null;
    working.current = null;
    void task.cancelAsync().catch(() => {});
    setPhase('idle');
    setProgress(empty);
  }

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      void transfer.current?.cancelAsync().catch(() => {});
      transfer.current = null;
    };
  }, []);

  async function download(url: string) {
    if (!FileSystem.cacheDirectory || !/^https?:\/\//i.test(url)) throw new Error('下载地址或缓存目录不可用');
    const filename = 'sncp-update-' + update.latestBuild + '-' + Date.now() + '.apk';
    const task = FileSystem.createDownloadResumable(url, FileSystem.cacheDirectory + filename, {}, event => {
      if (transfer.current !== task) return;
      setProgress({ written: event.totalBytesWritten, total: event.totalBytesExpectedToWrite });
    });
    transfer.current = task;
    setProgress(empty);
    setPhase('downloading');
    try {
      const response = await task.downloadAsync();
      if (transfer.current !== task) return;
      if (response?.status !== 200) throw new Error('下载失败');
      const info = await FileSystem.getInfoAsync(response.uri);
      if (transfer.current !== task) return;
      if (!info.exists || !info.size) throw new Error('文件为空');
      saved.current = filename;
      setProgress({ written: info.size, total: info.size });
    } catch {
      void task.cancelAsync().catch(() => {});
      if (transfer.current === task) {
        setError('下载失败，请检查网络和剩余空间后重试。');
        setPhase('error');
      }
    } finally {
      if (transfer.current === task) transfer.current = null;
      if (saved.current !== filename) void remove(filename);
    }
  }

  async function start() {
    if (working.current || !update.downloadUrl) return;
    // 取消后可以立即重新下载，迟到的旧任务不能开启安装或释放新任务。
    const run = Symbol();
    working.current = run;
    setError('');
    try {
      if (!installer) {
        setError('当前安装包缺少系统安装组件，请联系管理员。');
        setPhase('error');
        return;
      }
      if (!saved.current) await download(update.downloadUrl);
      if (working.current !== run || !mounted.current || !saved.current) return;
      if (AppState.currentState !== 'active') {
        setPhase('ready');
        return;
      }
      setPhase('checking');
      const result = await installer.install(saved.current, update.latestBuild);
      if (!mounted.current) return;
      if (result === 'invalid') {
        void remove(saved.current);
        saved.current = '';
        setError('安装包损坏，或版本、签名不匹配。请重新下载或联系管理员。');
        setPhase('error');
      } else if (result === 'permission') {
        setPhase('permission');
        awaitingPermission.current = true;
        await installer.openSettings();
      } else {
        setPhase('ready');
      }
    } catch {
      awaitingPermission.current = false;
      setError(saved.current ? '无法启动安装，请检查系统安装权限后重试。' : '无法开始下载，请检查更新地址。');
      setPhase(saved.current ? 'ready' : 'error');
    } finally {
      if (working.current === run) working.current = null;
    }
  }

  // 仅从安装授权页返回时自动续接。用户取消系统安装后保持手动重试，避免循环弹窗。
  useEffect(() => {
    const sub = AppState.addEventListener('change', state => {
      if (state !== 'active' || !awaitingPermission.current) return;
      awaitingPermission.current = false;
      void installer?.canInstall().then(allowed => {
        if (allowed && mounted.current) void start();
      }).catch(() => setError('无法读取安装权限，请重试。'));
    });
    return () => sub.remove();
  });

  return { phase, progress, error, start, cancel };
}
