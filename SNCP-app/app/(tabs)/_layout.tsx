import { Tabs } from 'expo-router';
import { useReducedMotion } from 'react-native-reanimated';
import { BottomDock } from '@/components/bottom-dock';
import { usePalette } from '@/hooks/use-palette';

export default function TabLayout() {
  const reduce = useReducedMotion();
  const c = usePalette();
  return (
    <Tabs
      tabBar={(props) => <BottomDock {...props} />}
      screenOptions={{
        headerShown: false,
        animation: reduce ? 'none' : 'fade',
        sceneStyle: { backgroundColor: c.paper },
      }}
    >
      <Tabs.Screen name="index" options={{ title: '首页' }} />
      <Tabs.Screen name="record" options={{ title: '记录' }} />
      <Tabs.Screen name="recommend" options={{ title: '推荐' }} />
      <Tabs.Screen name="settings" options={{ title: '我的' }} />
    </Tabs>
  );
}
