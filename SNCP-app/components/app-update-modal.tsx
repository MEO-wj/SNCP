import { ActivityIndicator, Image, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useReducedMotion } from 'react-native-reanimated';
import { Check } from 'phosphor-react-native';

import { LinkAction, Primary, Reveal, Tap } from '@/components/journal';
import { butterHatch as t } from '@/constants/tokens';
import { useApkUpdate } from '@/hooks/use-apk-update';
import { numberFont, useJournal } from '@/hooks/use-journal';
import type { AndroidUpdateCheckResult } from '@/services/update';

type Props = {
  visible: boolean;
  update: AndroidUpdateCheckResult | null;
  supportActionLabel?: string | null;
  supportActionLoading?: boolean;
  onDismiss: () => void;
  onSupportAction?: () => void;
};

export function AppUpdateModal(props: Props) {
  if (!props.visible || !props.update) return null;
  return <UpdateCard key={props.update.downloadUrl} {...props} update={props.update} />;
}

function size(bytes: number) {
  return (bytes / 1024 ** 2).toFixed(1);
}

function UpdateCard({
  update, onDismiss, onSupportAction, supportActionLabel, supportActionLoading,
}: Props & { update: AndroidUpdateCheckResult }) {
  const { s, c } = useJournal();
  const reduce = useReducedMotion();
  const { phase, progress, error, start, cancel } = useApkUpdate(update);
  const downloading = phase === 'downloading';
  const checking = phase === 'checking';
  const busy = downloading || checking || supportActionLoading;
  const dismissible = !update.mustUpdate && !busy;
  const percent = progress.total > 0 ? Math.min(100, Math.floor(progress.written * 100 / progress.total)) : null;
  const labels = {
    idle: '立即更新', downloading: '取消下载', checking: '正在校验',
    permission: '允许安装', ready: '继续安装', error: '重新下载',
  };
  const notes = update.releaseNotes.length ? update.releaseNotes : ['更新至最新版本，保留本机的应用数据。'];
  const version = (value: string | null, build: number | null) =>
    value && update.currentVersion !== update.latestVersion ? 'v' + value : 'Build ' + (build || '—');

  return (
    <Modal transparent visible animationType={reduce ? 'none' : 'fade'} statusBarTranslucent
      onRequestClose={() => { if (dismissible) onDismiss(); }}>
      <View style={styles.overlay}>
        {dismissible && <Pressable style={StyleSheet.absoluteFill} onPress={onDismiss} accessible={false} />}
        <Reveal style={[s.sticker, styles.card]}>
          <ScrollView bounces={false} contentContainerStyle={styles.content}>
            <View style={s.between}>
              <View style={styles.head}>
                <Text style={s.meta}>拧心食伴 · 版本更新</Text>
                <View style={styles.title}>
                  <View style={[styles.mark, { opacity: c.ink === t.colors.ink ? 1 : 0.32 }]} />
                  <Text style={[s.title, styles.headline]}>{update.mustUpdate ? '需要更新' : '发现新版本'}</Text>
                </View>
                <Text style={[s.heading, styles.version]}>
                  {version(update.currentVersion, update.currentBuild)} → {version(update.latestVersion, update.latestBuild)}
                </Text>
              </View>
              <Image source={require('@/assets/butter-hatch/update.png')} resizeMode="contain" accessible={false}
                style={styles.art} />
            </View>
            <View style={[styles.notes, { borderColor: c.hairline }]}>
              <Text style={s.heading}>更新内容</Text>
              {notes.map((note, index) => (
                <View key={index} style={styles.note}>
                  <Check size={16} weight="bold" color={c.ink} style={styles.tick} />
                  <Text style={[s.text, s.fill]}>{note}</Text>
                </View>
              ))}
            </View>
            {(downloading || checking || phase === 'ready' || phase === 'permission') && (
              <View style={styles.meter}>
                <View style={s.between}>
                  <Text style={[s.body, s.fill]}>
                    已下载 {size(progress.written)}{progress.total > 0 ? ' / ' + size(progress.total) : ''} MB
                  </Text>
                  {percent === null ? <ActivityIndicator color={c.green} /> :
                    <Text style={[s.section, styles.percent]}>{percent}%</Text>}
                </View>
                <View accessibilityRole="progressbar" accessibilityLabel="安装包下载进度"
                  accessibilityValue={percent === null ? { text: '正在下载' } : { min: 0, max: 100, now: percent }}
                  style={[styles.track, { backgroundColor: c.hairline }]}>
                  {percent !== null && <View style={[styles.fill, { backgroundColor: c.green, width: `${percent}%` }]} />}
                </View>
              </View>
            )}
            <Text accessibilityLiveRegion="polite" style={[error ? s.error : s.body, styles.center]}>
              {error || (phase === 'permission' ? '请允许“拧心食伴”安装应用，返回后继续安装。'
                : phase === 'ready' ? '安装包已下载，请在系统弹窗中确认安装。'
                : checking ? '正在核对安装包版本和签名…'
                : update.mustUpdate ? '完成本次更新后才能继续使用。' : '下载完成后，请在系统弹窗中确认安装。')}
            </Text>
            {downloading ? (
              <Tap style={[styles.cancel, { borderColor: c.ink }]} onPress={cancel}>
                <Text style={s.heading}>取消下载</Text>
              </Tap>
            ) : (
              <Primary label={labels[phase]} busy={checking} disabled={supportActionLoading} onPress={() => void start()} />
            )}
            {dismissible && <LinkAction label="稍后再说" onPress={onDismiss} />}
            {update.mustUpdate && supportActionLabel && onSupportAction && !downloading && !checking &&
              <LinkAction label={supportActionLoading ? '处理中…' : supportActionLabel} disabled={supportActionLoading} onPress={onSupportAction} />}
          </ScrollView>
        </Reveal>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: 'rgba(30,25,20,0.62)', padding: 20 },
  card: { maxWidth: 410, width: '100%', maxHeight: '88%', padding: 0, borderRadius: t.radius.sheet },
  content: { gap: 16, padding: 21 },
  head: { flex: 1, gap: 11 },
  title: { alignSelf: 'flex-start' },
  headline: { fontSize: 26, fontWeight: '700' },
  mark: { position: 'absolute', left: -3, right: -3, bottom: 0, height: 9, borderRadius: 6, backgroundColor: t.colors.butter, transform: [{ rotate: '-2deg' }] },
  version: { fontFamily: numberFont },
  art: { width: '30%', maxWidth: 96, height: 88, alignSelf: 'flex-start' },
  notes: { gap: 9, paddingVertical: 16, borderTopWidth: 1, borderBottomWidth: 1 },
  note: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  tick: { marginTop: 3 },
  meter: { gap: 8 },
  percent: { fontFamily: numberFont, fontStyle: 'italic', fontSize: 28 },
  track: { height: 9, borderRadius: 9, overflow: 'hidden' },
  fill: { height: '100%', borderRadius: 9 },
  center: { textAlign: 'center' },
  cancel: { borderRadius: t.radius.pill, borderWidth: 1.5, alignSelf: 'center', paddingHorizontal: 34, paddingVertical: 12 },
});
