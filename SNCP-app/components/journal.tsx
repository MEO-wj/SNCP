import { useEffect, type PropsWithChildren, type ReactNode } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type PressableProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';

import { Avatar } from '@/components/avatar';
import { useUserProfile } from '@/hooks/use-user-profile';
import { Bookmark, Sketch, Squiggle } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { numberFont, useJournal } from '@/hooks/use-journal';

export function Page({
  children,
  tab = false,
  contentStyle,
  footer,
}: PropsWithChildren<{
  tab?: boolean;
  contentStyle?: StyleProp<ViewStyle>;
  footer?: ReactNode;
}>) {
  const { s } = useJournal();
  return (
    <SafeAreaView style={s.safe} edges={tab ? ['top', 'left', 'right'] : undefined}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={s.fill}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerStyle={[s.page, contentStyle]}
          showsVerticalScrollIndicator={false}
        >
          {children}
        </ScrollView>
        {footer}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export function Reveal({
  children,
  style,
  sheet = false,
}: PropsWithChildren<{
  style?: StyleProp<ViewStyle>;
  sheet?: boolean;
}>) {
  const reduce = useReducedMotion();
  const progress = useSharedValue(reduce ? 1 : 0);
  useEffect(() => {
    progress.value = withTiming(1, {
      duration: sheet ? t.motion.sheet : t.motion.enter,
      easing: Easing.out(Easing.cubic),
    });
  }, [progress, sheet]);
  // 路由快速卸载时不依赖布局快照，浮层和页面共用同一条入场曲线。
  const motion = useAnimatedStyle(() => ({
    opacity: progress.value,
    transform: [{ translateY: (1 - progress.value) * (sheet ? 28 : 9) }],
  }));
  return <Animated.View style={[style, motion]}>{children}</Animated.View>;
}

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);
type TapProps = Omit<PressableProps, 'style'> & { style?: StyleProp<ViewStyle> };

export function Tap({ style, disabled, ...props }: TapProps) {
  const reduce = useReducedMotion();
  const scale = useSharedValue(1);
  const motion = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  return (
    <AnimatedPressable
      accessibilityRole="button"
      disabled={disabled}
      style={[style, motion, disabled && styles.disabled]}
      onPressIn={() => {
        if (!reduce) scale.value = withTiming(0.967, { duration: t.motion.press });
      }}
      onPressOut={() => {
        if (!reduce) scale.value = withTiming(1, { duration: t.motion.release });
      }}
      {...props}
    />
  );
}

type ActionProps = { label: string; onPress: () => void; disabled?: boolean; busy?: boolean };

export function Primary({ label, onPress, disabled, busy }: ActionProps) {
  const { c, s } = useJournal();
  return (
    <Tap
      onPress={onPress}
      disabled={disabled || busy}
      accessibilityState={{ busy, disabled: disabled || busy }}
      style={[s.row, styles.primary, { backgroundColor: c.ink }]}
    >
      {busy && <ActivityIndicator color={c.paper} />}
      <Text style={{ color: c.paper, fontSize: t.size.action, fontWeight: '600' }}>{label}</Text>
    </Tap>
  );
}

export function LinkAction({
  label,
  onPress,
  disabled,
  tone = 'default',
}: ActionProps & { tone?: 'default' | 'danger' }) {
  const { c } = useJournal();
  const color = tone === 'danger' ? c.danger : c.warmInk;
  return (
    <Tap onPress={onPress} disabled={disabled} style={styles.link}>
      <Text style={{ color, fontSize: t.size.tab, fontWeight: tone === 'danger' ? '600' : '400' }}>{label}</Text>
      <Squiggle color={color} width={Math.min(200, label.length * t.size.tab)} />
    </Tap>
  );
}

export function RoundKey({ children, label, onPress, disabled }: PropsWithChildren<ActionProps>) {
  const { s } = useJournal();
  return (
    <Tap style={s.key} accessibilityLabel={label} hitSlop={6} onPress={onPress} disabled={disabled}>
      {children}
    </Tap>
  );
}

export function JournalHeader({
  title,
  context = '拧心食伴',
  action,
  avatar,
}: {
  title: string;
  context?: string;
  action?: ReactNode;
  avatar?: string | null;
}) {
  const { s } = useJournal();
  const profile = useUserProfile();
  return (
    <View style={[s.row, { marginBottom: 22 }]}>
      <Avatar uri={avatar === undefined ? profile?.avatar_url : avatar} size={t.control.avatar} />
      <View style={s.fill}>
        <Text style={s.meta}>{context}</Text>
        <Text accessibilityRole="header" style={s.title}>
          {title}
        </Text>
      </View>
      {action}
    </View>
  );
}

export function Note({
  title,
  children,
  book = false,
  compact = false,
}: PropsWithChildren<{ title: string; book?: boolean; compact?: boolean }>) {
  const { s } = useJournal();
  return (
    <View style={[s.sticker, s.note, s.row, compact && { padding: 10 }]}>
      <Sketch name={book ? 'book' : 'doctor'} paper={t.colors.sticker} width={book && !compact ? 86 : 62} />
      <View style={[s.fill, { gap: 5 }]}>
        <Text style={[s.heading, { paddingRight: 28 }]}>{title}</Text>
        {children}
      </View>
      {!book && <Bookmark />}
    </View>
  );
}

export function Figures({ items }: { items: [string, string][] }) {
  const { c, s } = useJournal();
  return (
    <View style={[styles.figures, { borderColor: c.hairline }]}>
      {items.map(([value, label], i) => (
        <View key={label} style={[styles.figure, { borderColor: c.hairline, borderLeftWidth: i ? 1 : 0 }]}>
          <Text style={[s.title, { fontFamily: numberFont, fontWeight: '700' }]}>{value}</Text>
          <Text style={s.meta}>{label}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  disabled: { opacity: 0.56 },
  primary: {
    minHeight: t.control.primaryHeight,
    paddingVertical: 10,
    justifyContent: 'center',
    marginHorizontal: 4,
    borderRadius: t.radius.pill,
  },
  link: { minHeight: 44, alignSelf: 'center', justifyContent: 'center', alignItems: 'center', gap: 4 },
  figures: { flexDirection: 'row', borderTopWidth: 1, borderBottomWidth: 1, paddingVertical: 14 },
  figure: { flex: 1, alignItems: 'center', gap: 4 },
});
