import { Stack } from 'expo-router';
import { useReducedMotion } from 'react-native-reanimated';
import { usePalette } from '@/hooks/use-palette';

export default function SettingsLayout() {
  const c = usePalette();
  const reduce = useReducedMotion();
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        animation: reduce ? 'none' : 'default',
        contentStyle: { backgroundColor: c.paper },
      }}
    />
  );
}
