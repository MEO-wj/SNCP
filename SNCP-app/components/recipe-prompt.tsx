import { ActivityIndicator, Text, View } from 'react-native';
import { ArrowUp, X } from 'phosphor-react-native';

import { Tap } from '@/components/journal';
import { JournalInput } from '@/components/journal-input';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';

type Props = {
  value: string;
  status: string;
  active: boolean;
  onChange: (value: string) => void;
  onSubmit: (value: string) => void;
};

export function RecipePrompt({ value, status, active, onChange, onSubmit }: Props) {
  const { c, s } = useJournal();
  const submit = () => {
    if (value.trim()) onSubmit(value.trim());
  };

  return (
    <View style={[s.page, { flexGrow: 0, paddingTop: 0, paddingBottom: 12 }]}>
      <View style={[s.row, { justifyContent: 'center', minHeight: 32, gap: 7 }]}>
        {!!status && <ActivityIndicator color={c.secondary} size="small" />}
        <Text accessibilityLiveRegion="polite" style={s.meta}>{status}</Text>
      </View>
      <View style={[s.row, {
        borderRadius: t.radius.note, backgroundColor: c.sticker, borderColor: c.faint,
        borderWidth: 1, paddingLeft: 14, paddingRight: 7, paddingVertical: 2,
      }]}>
        <JournalInput
          accessibilityLabel="今天想吃点什么"
          placeholder="今天想吃点什么？"
          placeholderTextColor={c.secondary}
          style={[s.input, s.fill]}
          value={value}
          onChangeText={onChange}
          returnKeyType="send"
          maxLength={200}
          onSubmitEditing={submit}
        />
        {(!!value || active) && (
          <Tap
            accessibilityLabel="清空搜索"
            hitSlop={8}
            onPress={() => {
              onChange('');
              if (active) onSubmit('');
            }}
          >
            <X size={17} color={c.secondary} />
          </Tap>
        )}
        <Tap
          accessibilityLabel="发送"
          hitSlop={4}
          disabled={!value.trim()}
          onPress={submit}
          style={[s.key, { backgroundColor: c.ink }]}
        >
          <ArrowUp size={20} color={c.sticker} weight="bold" />
        </Tap>
      </View>
    </View>
  );
}
