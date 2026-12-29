import { StyleSheet, Text, View } from 'react-native';

import { Squiggle } from '@/components/journal-art';
import { useJournal } from '@/hooks/use-journal';

type RoleKind = 'webmaster' | 'admin' | 'member';

// 角色沿用 Butter Hatch 手绘波浪线强调方式：文字保持墨色，底部波浪线用红、黄、灰区分身份。
const ROLE_BADGES: Record<RoleKind, { label: string; color: string }> = {
  webmaster: { label: '站长', color: '#C53B2F' },
  admin: { label: '管理员', color: '#D9A300' },
  member: { label: '成员', color: '#8F887A' },
};

function resolveRole(roles?: string[] | null): RoleKind {
  if (roles?.includes('webmaster')) return 'webmaster';
  if (roles?.includes('admin')) return 'admin';
  return 'member';
}

export function RoleBadge({ roles }: { roles?: string[] | null }) {
  const { c } = useJournal();
  const kind = resolveRole(roles);
  const { label, color } = ROLE_BADGES[kind];
  const width = Math.max(24, label.length * 13 + 8);
  return (
    <View style={styles.badge} accessibilityLabel={`角色：${label}`}>
      <Text style={[styles.label, { color: c.ink }]}>{label}</Text>
      <Squiggle color={color} width={width} />
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: 'flex-start',
    alignItems: 'flex-start',
    gap: 1,
    paddingBottom: 1,
  },
  label: {
    fontSize: 13,
    fontWeight: '600',
    lineHeight: 17,
    letterSpacing: 0.2,
  },
});
