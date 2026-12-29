import { StyleSheet, Text, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';

import { useJournal } from '@/hooks/use-journal';

type RoleKind = 'webmaster' | 'admin' | 'member';

// 角色强调沿用首页“好好吃饭”的背景高亮思路：粗波浪线穿过文字底部作为彩色背景，文字始终保持墨色可读。
const ROLE_BADGES: Record<RoleKind, { label: string; color: string }> = {
  webmaster: { label: '站长', color: '#DB6258' },
  admin: { label: '管理员', color: '#F4C84A' },
  member: { label: '成员', color: '#C2BBAC' },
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
  const width = Math.max(38, label.length * 14 + 8);
  const wavePath = `M1 9${'q5 -5 10 0t10 0'.repeat(Math.ceil(width / 20))}`;
  return (
    <View style={[styles.badge, { width }]} accessibilityLabel={`角色：${label}`}>
      <View pointerEvents="none" style={styles.wave}>
        <Svg width={width} height={18}>
          <Path
            d={wavePath}
            stroke={color}
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={6}
            opacity={0.9}
          />
        </Svg>
      </View>
      <Text style={[styles.label, { color: c.ink }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    height: 20,
    alignSelf: 'flex-start',
    alignItems: 'center',
    justifyContent: 'center',
    position: 'relative',
  },
  wave: {
    ...StyleSheet.absoluteFillObject,
    top: 7,
    alignItems: 'center',
    justifyContent: 'center',
  },
  label: {
    zIndex: 2,
    fontSize: 13,
    fontWeight: '800',
    lineHeight: 17,
    letterSpacing: 0.2,
  },
});
