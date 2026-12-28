import { CaretLeft } from 'phosphor-react-native';
import { Text, View } from 'react-native';
import { RoundKey } from '@/components/journal';
import { useJournal } from '@/hooks/use-journal';

export function PageHeader({ title, onBack }: { title: string; onBack: () => void }) {
  const { c, s } = useJournal();
  return (
    <View style={s.row}>
      <RoundKey label="返回" onPress={onBack}>
        <CaretLeft size={18} color={c.ink} />
      </RoundKey>
      <Text accessibilityRole="header" style={s.title}>
        {title}
      </Text>
    </View>
  );
}
