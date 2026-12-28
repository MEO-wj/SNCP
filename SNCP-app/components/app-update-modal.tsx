import { useReducedMotion } from 'react-native-reanimated';
import { useMemo } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { ArrowSquareOut, DownloadSimple, RocketLaunch, ShieldWarning } from 'phosphor-react-native';

import { type Palette } from '@/constants/palette';
import { usePalette } from '@/hooks/use-palette';
import type { AndroidUpdateCheckResult } from '@/services/update';

type Props = {
  visible: boolean;
  update: AndroidUpdateCheckResult | null;
  opening: boolean;
  supportActionLabel?: string | null;
  supportActionLoading?: boolean;
  onConfirm: () => void;
  onDismiss: () => void;
  onSupportAction?: () => void;
};

function formatVersionLabel(version: string | null, build: number | null) {
  const versionText = version ? `v${version}` : '未知版本';
  if (build === null || build <= 0) {
    return versionText;
  }
  return `${versionText} · 构建号 ${build}`;
}

function formatPublishedAt(value: string | null) {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export function AppUpdateModal({
  visible,
  update,
  opening,
  supportActionLabel,
  supportActionLoading = false,
  onConfirm,
  onDismiss,
  onSupportAction,
}: Props) {
  const reduce = useReducedMotion();
  const palette = usePalette();
  const styles = useMemo(() => createStyles(palette), [palette]);

  if (!visible || !update) {
    return null;
  }

  const releaseNotes = update.releaseNotes.length
    ? update.releaseNotes
    : ['发现新的安卓安装包，可下载后覆盖安装。'];
  const publishedAtLabel = formatPublishedAt(update.publishedAt);
  const showSupportAction = update.mustUpdate && Boolean(supportActionLabel) && onSupportAction;

  return (
    <Modal transparent animationType={reduce ? 'none' : 'fade'} visible={visible} statusBarTranslucent>
      <View style={styles.overlay}>
        {!update.mustUpdate ? <Pressable style={styles.backdropTap} onPress={onDismiss} /> : null}
        <View style={styles.card}>
          <View style={styles.badgeRow}>
            <View style={[styles.badge, update.mustUpdate ? styles.badgeDanger : styles.badgeWarm]}>
              {update.mustUpdate ? (
                <ShieldWarning size={14} color={palette.error} weight="fill" />
              ) : (
                <RocketLaunch size={14} color={palette.ink} weight="fill" />
              )}
              <Text style={[styles.badgeText, update.mustUpdate ? styles.badgeTextDanger : null]}>
                {update.mustUpdate ? '需要升级' : '发现新版本'}
              </Text>
            </View>
            <View style={styles.versionPill}>
              <Text style={styles.versionPillText}>
                {update.latestVersion ? `v${update.latestVersion}` : '新版本'}
              </Text>
            </View>
          </View>

          <Text style={styles.title}>{update.mustUpdate ? '需要更新安装包' : '检测到新的安装包'}</Text>
          <Text style={styles.subtitle}>
            {update.mustUpdate
              ? '当前版本已低于最低支持版本，请下载新安装包后继续使用。'
              : '已有新版本可下载，安装后即可使用最新能力。'}
          </Text>

          {publishedAtLabel ? (
            <View style={styles.metaPill}>
              <Text style={styles.metaPillText}>{`发布时间 ${publishedAtLabel}`}</Text>
            </View>
          ) : null}

          <View style={styles.versionPanel}>
            <View style={styles.versionBlock}>
              <Text style={styles.versionLabel}>当前</Text>
              <Text style={styles.versionValue}>
                {formatVersionLabel(update.currentVersion, update.currentBuild)}
              </Text>
            </View>
            <View style={styles.versionDivider} />
            <View style={styles.versionBlock}>
              <Text style={styles.versionLabel}>最新</Text>
              <Text style={styles.versionValue}>
                {formatVersionLabel(update.latestVersion, update.latestBuild)}
              </Text>
            </View>
          </View>

          <View style={styles.notesCard}>
            <View style={styles.notesHeader}>
              <DownloadSimple size={16} color={palette.ink} weight="fill" />
              <Text style={styles.notesTitle}>更新内容</Text>
            </View>
            <ScrollView
              style={styles.notesList}
              contentContainerStyle={styles.notesContent}
              showsVerticalScrollIndicator={false}
            >
              {releaseNotes.map((note, index) => (
                <View key={`${note}-${index}`} style={styles.noteRow}>
                  <View style={styles.noteDot} />
                  <Text style={styles.noteText}>{note}</Text>
                </View>
              ))}
            </ScrollView>
          </View>

          <View style={styles.actionRow}>
            {!update.mustUpdate ? (
              <Pressable style={styles.secondaryButton} onPress={onDismiss} disabled={opening}>
                <Text style={styles.secondaryButtonText}>稍后再说</Text>
              </Pressable>
            ) : null}
            <Pressable
              style={[styles.primaryButton, update.mustUpdate ? styles.primaryButtonWide : null]}
              onPress={onConfirm}
              disabled={opening}
            >
              {opening ? (
                <ActivityIndicator size="small" color={palette.plateDark} />
              ) : (
                <ArrowSquareOut size={16} color={palette.plateDark} weight="bold" />
              )}
              <Text style={styles.primaryButtonText}>{opening ? '正在打开' : '立即下载'}</Text>
            </Pressable>
          </View>

          {showSupportAction ? (
            <Pressable
              style={[styles.supportButton, supportActionLoading && styles.supportButtonDisabled]}
              onPress={onSupportAction}
              disabled={supportActionLoading || opening}
            >
              {supportActionLoading ? <ActivityIndicator size="small" color={palette.warmInk} /> : null}
              <Text style={styles.supportButtonText}>
                {supportActionLoading ? '处理中...' : supportActionLabel}
              </Text>
            </Pressable>
          ) : null}
        </View>
      </View>
    </Modal>
  );
}

function createStyles(palette: Palette) {
  return StyleSheet.create({
    overlay: {
      flex: 1,
      backgroundColor: 'rgba(10, 8, 7, 0.58)',
      justifyContent: 'center',
      paddingHorizontal: 22,
    },
    backdropTap: {
      ...StyleSheet.absoluteFillObject,
    },
    card: {
      borderRadius: 28,
      paddingHorizontal: 20,
      paddingVertical: 20,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.sticker,
      gap: 16,
      shadowColor: palette.ink,
      shadowOpacity: 0.16,
      shadowRadius: 24,
      shadowOffset: { width: 0, height: 12 },
      elevation: 10,
    },
    badgeRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 12,
    },
    badge: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      paddingHorizontal: 12,
      paddingVertical: 8,
      borderRadius: 999,
      borderWidth: 1,
    },
    badgeWarm: {
      borderColor: palette.sheet,
      backgroundColor: palette.paper,
    },
    badgeDanger: {
      borderColor: palette.hairline,
      backgroundColor: palette.sheet,
    },
    badgeText: {
      fontSize: 12,
      fontWeight: '800',
      color: palette.ink,
    },
    badgeTextDanger: {
      color: palette.error,
    },
    versionPill: {
      paddingHorizontal: 12,
      paddingVertical: 8,
      borderRadius: 999,
      borderWidth: 1,
      borderColor: palette.sheet,
      backgroundColor: palette.sheet,
    },
    versionPillText: {
      fontSize: 12,
      fontWeight: '800',
      color: palette.ink,
    },
    title: {
      fontSize: 24,
      lineHeight: 30,
      fontWeight: '900',
      color: palette.ink,
    },
    subtitle: {
      marginTop: -8,
      fontSize: 14,
      lineHeight: 22,
      color: palette.secondary,
    },
    metaPill: {
      alignSelf: 'flex-start',
      paddingHorizontal: 12,
      paddingVertical: 8,
      borderRadius: 999,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.sheet,
      marginTop: -4,
    },
    metaPillText: {
      fontSize: 12,
      fontWeight: '700',
      color: palette.warmInk,
    },
    versionPanel: {
      flexDirection: 'row',
      alignItems: 'stretch',
      borderRadius: 22,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.sheet,
      overflow: 'hidden',
    },
    versionBlock: {
      flex: 1,
      paddingHorizontal: 16,
      paddingVertical: 14,
      gap: 6,
    },
    versionDivider: {
      width: 1,
      backgroundColor: palette.hairline,
    },
    versionLabel: {
      fontSize: 12,
      fontWeight: '700',
      color: palette.secondary,
    },
    versionValue: {
      fontSize: 14,
      lineHeight: 20,
      fontWeight: '800',
      color: palette.ink,
    },
    notesCard: {
      borderRadius: 22,
      borderWidth: 1,
      borderColor: palette.sheet,
      backgroundColor: palette.paper,
      padding: 16,
      gap: 12,
      maxHeight: 220,
    },
    notesHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
    },
    notesTitle: {
      fontSize: 13,
      fontWeight: '800',
      color: palette.ink,
    },
    notesList: {
      flexGrow: 0,
    },
    notesContent: {
      gap: 10,
    },
    noteRow: {
      flexDirection: 'row',
      alignItems: 'flex-start',
      gap: 10,
    },
    noteDot: {
      width: 7,
      height: 7,
      borderRadius: 999,
      marginTop: 7,
      backgroundColor: palette.ink,
      flexShrink: 0,
    },
    noteText: {
      flex: 1,
      fontSize: 14,
      lineHeight: 21,
      color: palette.ink,
    },
    actionRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'flex-end',
      gap: 12,
    },
    secondaryButton: {
      height: 52,
      paddingHorizontal: 18,
      borderRadius: 18,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.sheet,
      alignItems: 'center',
      justifyContent: 'center',
    },
    secondaryButtonText: {
      fontSize: 15,
      fontWeight: '800',
      color: palette.warmInk,
    },
    primaryButton: {
      minWidth: 148,
      height: 52,
      paddingHorizontal: 18,
      borderRadius: 18,
      backgroundColor: palette.butter,
      alignItems: 'center',
      justifyContent: 'center',
      flexDirection: 'row',
      gap: 8,
    },
    primaryButtonWide: {
      flex: 1,
    },
    primaryButtonText: {
      fontSize: 15,
      fontWeight: '600',
      color: palette.plateDark,
    },
    supportButton: {
      minHeight: 48,
      borderRadius: 16,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.sheet,
      alignItems: 'center',
      justifyContent: 'center',
      flexDirection: 'row',
      gap: 8,
      paddingHorizontal: 16,
    },
    supportButtonDisabled: {
      opacity: 0.74,
    },
    supportButtonText: {
      fontSize: 14,
      fontWeight: '800',
      color: palette.warmInk,
    },
  });
}
