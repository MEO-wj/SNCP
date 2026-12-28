import { useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Bell } from 'phosphor-react-native';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { JournalHeader, LinkAction, Page, Primary, Reveal, RoundKey } from '@/components/journal';
import { Sketch } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { formatDateLabel } from '@/utils/date';

export default function HomeScreen() {
  const router = useRouter();
  const { c, s } = useJournal();
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const available = height - insets.top - insets.bottom;
  const compact = available < 730;
  const size = Math.min(width >= 430 ? t.size.cover : t.size.compactCover, width * 0.13, available * 0.063);
  const headline = [styles.headline, { color: c.ink, fontSize: size, lineHeight: Math.round(size * 1.22) }];
  const artWidth = Math.min(width - 40, available * (compact ? 0.354 : 0.426), 465);
  return (
    <Page tab contentStyle={{ justifyContent: 'space-between', paddingBottom: compact ? 10 : 26 }}>
      <JournalHeader
        title="拧心食伴"
        context={formatDateLabel()}
        action={
          <RoundKey label="提醒设置" onPress={() => router.push('/reminders')}>
            <Bell size={19} color={c.ink} />
          </RoundKey>
        }
      />
      <View style={[styles.copy, compact && { paddingTop: 0 }]}>
        <Text style={headline}>再忙，也要</Text>
        <View style={{ alignSelf: 'flex-start' }}>
          <View
            style={[styles.highlight, { backgroundColor: c.ink === t.colors.ink ? c.butter : c.plateOlive }]}
          />
          <Text style={headline}>好好吃饭。</Text>
        </View>
        <Text style={[s.body, { marginTop: compact ? 8 : 16, fontSize: 16 }]}>今天这顿，我陪你记。</Text>
      </View>
      <Reveal style={[styles.art, compact && { marginVertical: 10 }]}>
        <Sketch width={artWidth} name="meal" />
      </Reveal>
      <View style={{ gap: 10 }}>
        <Primary label="记录这一餐" onPress={() => router.navigate('/record')} />
        <View style={[s.row, { justifyContent: 'space-evenly' }]}>
          <LinkAction label="观看趋势" onPress={() => router.push('/trend')} />
          <LinkAction label="看看推荐食谱" onPress={() => router.navigate('/recommend')} />
        </View>
      </View>
    </Page>
  );
}

const styles = StyleSheet.create({
  copy: { paddingHorizontal: 4, paddingTop: 10 },
  headline: { fontWeight: '600', letterSpacing: -1.2 },
  highlight: {
    position: 'absolute',
    bottom: 4,
    left: 0,
    width: '82%',
    height: '29%',
    transform: [{ rotate: '-2deg' }],
  },
  art: { alignItems: 'center', marginVertical: 20 },
});
