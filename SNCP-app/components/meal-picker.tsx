import { useState, type PropsWithChildren } from 'react';
import {
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { CaretDown, MagnifyingGlass, X } from 'phosphor-react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useReducedMotion } from 'react-native-reanimated';
import { JournalInput } from '@/components/journal-input';
import { Primary, Reveal, RoundKey, Tap } from '@/components/journal';
import {
  FOOD_CATALOG,
  FOOD_CATEGORIES,
  FOOD_WEIGHT_OPTIONS,
  type FoodCategory,
  type FoodCatalogItem,
} from '@/constants/food-catalog';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';

export function MealSheet({ children, title, close, busy }: PropsWithChildren<{ title: string; close: () => void; busy?: boolean }>) {
  const { c, s } = useJournal();
  const reduce = useReducedMotion();
  return (
    <Modal transparent visible onRequestClose={() => !busy && close()} animationType={reduce ? 'none' : 'fade'}>
      <KeyboardAvoidingView style={styles.overlay} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <Pressable accessibilityLabel="关闭面板" disabled={busy} style={StyleSheet.absoluteFill} onPress={close} />
        <Reveal sheet style={[styles.sheet, { backgroundColor: c.sheet }]}>
          <SafeAreaView edges={['bottom']} style={{ flexShrink: 1 }}>
            <View style={[s.between, { marginBottom: 14 }]}>
              <Text style={s.section}>{title}</Text>
              <RoundKey label="关闭" disabled={busy} onPress={close}>
                <X size={17} color={c.ink} />
              </RoundKey>
            </View>
            {children}
          </SafeAreaView>
        </Reveal>
      </KeyboardAvoidingView>
    </Modal>
  );
}

export function FoodPicker({
  adding,
  category,
  close,
  onSelect,
}: {
  adding: boolean;
  category: FoodCategory;
  close: () => void;
  onSelect: (item: FoodCatalogItem) => void;
}) {
  const { c, s } = useJournal();
  const [query, setQuery] = useState('');
  const [expanded, setExpanded] = useState<FoodCategory | ''>(category);
  const keyword = query.toLowerCase().replace(/\s+/g, '');
  const matches = FOOD_CATALOG.filter((item) =>
    (item.name + item.portionHint + item.id).toLowerCase().replace(/\s+/g, '').includes(keyword),
  );
  return (
    <MealSheet title={adding ? '新增食物' : '更换食物'} close={close}>
      <View style={[s.row, s.rule]}>
        <MagnifyingGlass size={18} color={c.secondary} />
        <JournalInput
          style={[s.input, s.fill]}
          value={query}
          onChangeText={setQuery}
          placeholder="搜索食物"
          placeholderTextColor={c.secondary}
        />
      </View>
      <ScrollView keyboardShouldPersistTaps="handled">
        {!matches.length && (
          <Text style={[s.body, { paddingVertical: 18 }]}>没有匹配的食物，换个关键词试试。</Text>
        )}
        {FOOD_CATEGORIES.map((group) => {
          const foods = matches.filter((item) => item.category === group.value);
          if (!foods.length) return null;
          const active = !!keyword || expanded === group.value;
          return (
            <View key={group.value}>
              <Tap
                style={[s.row, s.rule, styles.line]}
                disabled={!!keyword}
                accessibilityState={{ expanded: active }}
                onPress={() => setExpanded(active ? '' : group.value)}
              >
                <View style={s.fill}>
                  <Text style={s.heading}>
                    {group.label} · {foods.length} 项
                  </Text>
                  <Text style={s.meta}>{group.hint}</Text>
                </View>
                {!keyword && (
                  <CaretDown
                    color={c.ink}
                    size={17}
                    style={{ transform: [{ rotate: active ? '180deg' : '0deg' }] }}
                  />
                )}
              </Tap>
              {active &&
                foods.map((item) => (
                  <Tap
                    key={item.id}
                    style={[s.rule, styles.line, { marginLeft: 16 }]}
                    onPress={() => onSelect(item)}
                  >
                    <View style={s.between}>
                      <Text style={[s.heading, s.fill]}>{item.name}</Text>
                      <Text style={s.body}>默认 {item.defaultWeightG} 克</Text>
                    </View>
                    <Text style={s.meta}>
                      {item.portionHint.replace(/(\d)g\b/g, '$1 克').replace(/(\d)ml\b/gi, '$1 毫升')}
                    </Text>
                  </Tap>
                ))}
            </View>
          );
        })}
      </ScrollView>
    </MealSheet>
  );
}

export function WeightPicker({
  name,
  weight,
  close,
  onSelect,
}: {
  name: string;
  weight: number;
  close: () => void;
  onSelect: (weight: number) => void;
}) {
  const { c, s } = useJournal();
  const [value, setValue] = useState(weight ? String(weight) : '');
  const number = Number(value);
  const valid = Number.isFinite(number) && number > 0;
  return (
    <MealSheet title="调整重量" close={close}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 18 }}>
        <Text style={s.body}>{name} · 选择常用分量或填写克重</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 9 }}>
          {FOOD_WEIGHT_OPTIONS.map((option) => (
            <Tap
              key={option}
              style={[
                styles.option,
                { backgroundColor: option === weight ? c.butter : c.sheet, borderColor: c.hairline },
              ]}
              onPress={() => onSelect(option)}
            >
              <Text style={[s.text, option === weight && { color: t.colors.ink }]}>{option} 克</Text>
            </Tap>
          ))}
        </View>
        <View style={[s.row, s.rule]}>
          <JournalInput
            value={value}
            selectTextOnFocus
            keyboardType="decimal-pad"
            style={[s.fill, s.input]}
            placeholder="自定义克重"
            accessibilityLabel="自定义克重"
            placeholderTextColor={c.secondary}
            onChangeText={setValue}
          />
          <Text style={s.text}>克</Text>
        </View>
        {!valid && <Text style={s.error}>请输入大于零的克重。</Text>}
        <Primary label="应用" disabled={!valid} onPress={() => onSelect(number)} />
      </ScrollView>
    </MealSheet>
  );
}

const styles = StyleSheet.create({
  overlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(34,35,34,0.36)' },
  sheet: {
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
    maxHeight: '88%',
    padding: 20,
    borderTopLeftRadius: 22,
    borderTopRightRadius: 22,
  },
  line: { paddingVertical: 14, gap: 4 },
  option: {
    minHeight: 44,
    paddingHorizontal: 14,
    borderWidth: 1,
    borderRadius: 14,
    justifyContent: 'center',
  },
});
