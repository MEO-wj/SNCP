import type { BottomTabBarProps } from '@react-navigation/bottom-tabs';
import { getFocusedRouteNameFromRoute } from '@react-navigation/native';
import { Camera, House, Sparkle, User } from 'phosphor-react-native';
import { StyleSheet, Text, View } from 'react-native';
import Animated, { useAnimatedStyle, withTiming } from 'react-native-reanimated';
import Svg, { Path } from 'react-native-svg';

import { HapticTab } from '@/components/haptic-tab';
import { Squiggle } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { usePalette } from '@/hooks/use-palette';

const icons = { index: House, record: Camera, recommend: Sparkle, settings: User };

function Marker({ active, color }: { active: boolean; color: string }) {
  const style = useAnimatedStyle(() => ({
    transform: [{ scaleX: withTiming(active ? 1 : 0, { duration: t.motion.select }) }],
  }));
  return (
    <Animated.View style={style}>
      <Squiggle color={color} />
    </Animated.View>
  );
}

export function BottomDock({ state, descriptors, navigation, insets }: BottomTabBarProps) {
  const c = usePalette();
  const current = state.routes[state.index];
  if (current.name === 'settings' && (getFocusedRouteNameFromRoute(current) ?? 'index') !== 'index')
    return null;
  return (
    <View style={{ backgroundColor: c.paper, paddingBottom: Math.max(insets.bottom, 8) }}>
      <Svg width="100%" height={6} viewBox="0 0 402 6" preserveAspectRatio="none">
        <Path d={`M-1 3q15 2 29 0${'t29 0'.repeat(14)}`} fill="none" stroke={c.ink} strokeWidth={1.4} />
      </Svg>
      <View style={styles.bar}>
        {state.routes.map((route, i) => {
          const active = state.index === i;
          const color = active ? c.ink : c.secondary;
          const Icon = icons[route.name as keyof typeof icons];
          const title = descriptors[route.key].options.title;
          return (
            <HapticTab
              key={route.key}
              style={styles.tab}
              accessibilityRole="tab"
              accessibilityLabel={title}
              accessibilityState={{ selected: active }}
              onLongPress={() => navigation.emit({ type: 'tabLongPress', target: route.key })}
              onPress={() => {
                const event = navigation.emit({
                  type: 'tabPress',
                  target: route.key,
                  canPreventDefault: true,
                });
                if (!active && !event.defaultPrevented) navigation.navigate(route.name, route.params);
              }}
            >
              <Icon size={t.control.tabIcon} color={color} weight={active ? 'bold' : 'regular'} />
              <Text style={{ fontSize: 12, fontWeight: active ? '600' : '500', color }}>{title}</Text>
              <Marker active={active} color={color} />
            </HapticTab>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { flexDirection: 'row', width: '100%', maxWidth: 560, alignSelf: 'center', paddingHorizontal: 10 },
  tab: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 3, minHeight: 60, paddingTop: 4 },
});
