import { useRef, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { Check, Trash } from 'phosphor-react-native';
import Animated, { FadeOut, LinearTransition, useReducedMotion } from 'react-native-reanimated';

import { LinkAction, Reveal, Tap } from '@/components/journal';
import { MealSheet } from '@/components/meal-picker';
import { MealSketch } from '@/components/meal-type';
import { butterHatch as t } from '@/constants/tokens';
import { numberFont, useJournal } from '@/hooks/use-journal';
import { mealLabels, type MealRecord } from '@/services/meals';

type Selection = number[] | null;

function MealCard({ meal, checked, toggle }: {
  meal: MealRecord;
  checked: boolean;
  toggle?: () => void;
}) {
  const { c, s } = useJournal();
  const { width, fontScale } = useWindowDimensions();
  const compact = width < 360 || fontScale > 1.2;
  const label = mealLabels[meal.meal_type] ?? '餐食';
  const kcal = meal.totals ? Math.round(meal.totals.calories) + ' 千卡' : '';
  const paper = [s.sticker, styles.card, { backgroundColor: c.mealPaper, borderColor: checked ? c.danger : c.hairline }];
  const content = (
    <>
      <View style={[s.between, s.rule, styles.cardHead]}>
        <View style={[s.row, styles.identity]}>
          {toggle && (
            <View style={[styles.check, { borderColor: checked ? c.danger : c.secondary, backgroundColor: checked ? c.danger : 'transparent' }]}>
              {checked && <Reveal><Check weight="bold" color={c.sticker} size={15} /></Reveal>}
            </View>
          )}
          <MealSketch type={meal.meal_type} size={compact ? 42 : 54} />
          <View style={styles.title}>
            <Text style={compact ? s.heading : s.section}>{label}</Text>
            <Text style={compact ? s.meta : s.body}>{meal.local_time}</Text>
          </View>
        </View>
        {!!kcal && <Text style={[s.heading, styles.calories]}>{kcal}</Text>}
      </View>
      {meal.items.map((item, i) => (
        <View key={i} style={[s.between, styles.item]}>
          <Text style={[s.text, styles.food, s.fill]}>{item.food_name || '未命名食物'}</Text>
          <Text style={[s.body, styles.food]}>{item.weight_g == null ? '份量未记录' : item.weight_g + ' 克'}</Text>
        </View>
      ))}
    </>
  );
  if (!toggle) return <View style={paper}>{content}</View>;
  return (
    <Tap accessibilityRole="checkbox" accessibilityState={{ checked }} style={paper}
      accessibilityLabel={[label, meal.local_time, kcal, ...meal.items.map(item => item.food_name)].join(' ')}
      onPress={toggle}>
      {content}
    </Tap>
  );
}

export function DayMeals({ date, records, selection, onChange }: {
  date: string;
  records: MealRecord[];
  selection: Selection;
  onChange: (value: Selection) => void;
}) {
  const { c, s } = useJournal();
  const reduce = useReducedMotion();
  if (!records.length) return null;

  return (
    <View style={{ gap: 12 }}>
      <View style={s.between}>
        <View>
          <Text style={s.meta}>{date}</Text>
          <Text style={s.section}>{selection ? '选择餐食记录' : '餐食记录'}</Text>
          <View style={[styles.underline, { backgroundColor: c.butter }]} />
        </View>
        {selection ? (
          <Tap style={styles.key} onPress={() => onChange(null)}><Text style={s.heading}>取消</Text></Tap>
        ) : (
          <Tap style={styles.key} accessibilityLabel="删除餐食记录" onPress={() => onChange([])}>
            <Trash size={25} color={c.danger} />
          </Tap>
        )}
      </View>
      {records.map(meal => {
        const id = meal.meal_id;
        const checked = selection?.includes(id) ?? false;
        return (
          <Animated.View key={id} layout={reduce ? undefined : LinearTransition.duration(t.motion.enter)}
            exiting={reduce ? undefined : FadeOut.duration(t.motion.release)}>
            <MealCard meal={meal} checked={checked} toggle={selection ? () =>
              onChange(checked ? selection.filter(value => value !== id) : [...selection, id]) : undefined} />
          </Animated.View>
        );
      })}
    </View>
  );
}

export function DeleteMealsBar({ records, date, onDelete, onReload }: {
  records: MealRecord[];
  date: string;
  onDelete: () => Promise<void>;
  onReload: () => void;
}) {
  const { c, s } = useJournal();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);

  const remove = async () => {
    if (lock.current || !records.length) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await onDelete();
    } catch (err) {
      setError(err instanceof Error && !(err instanceof TypeError) ? err.message : '连接失败，请检查网络后重试');
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };

  return (
    <Reveal style={[styles.bar, { backgroundColor: c.paper, borderColor: c.hairline }]}>
      <Tap style={[s.row, styles.delete, { borderColor: c.danger }]} disabled={!records.length}
        onPress={() => { setError(''); setConfirm(true); }}>
        <Trash size={21} color={c.danger} />
        <Text style={[s.heading, { color: c.danger }]}>删除所选（{records.length}）</Text>
      </Tap>
      {confirm && (
        <MealSheet title={'删除这 ' + records.length + ' 条餐食记录？'} close={() => setConfirm(false)} busy={busy}>
          <Text style={s.body}>{date} · 删除后无法恢复</Text>
          <ScrollView style={styles.summary} contentContainerStyle={{ gap: 10 }}>
            {records.map(meal => (
              <View key={meal.meal_id} style={s.row}>
                <Text style={s.heading}>{mealLabels[meal.meal_type] ?? '餐食'}　{meal.local_time}</Text>
                <Text style={[s.body, s.fill]} numberOfLines={2}>{meal.items.map(item => item.food_name).join('、')}</Text>
              </View>
            ))}
          </ScrollView>
          {!!error && (
            <View style={s.between}>
              <Text accessibilityRole="alert" style={[s.error, s.fill]}>{error}</Text>
              <LinkAction label="刷新记录" onPress={onReload} />
            </View>
          )}
          <View style={s.row}>
            <Tap style={[s.fill, styles.key]} disabled={busy} onPress={() => setConfirm(false)}>
              <Text style={s.heading}>取消删除</Text>
            </Tap>
            <Tap style={[s.row, s.fill, styles.delete, { borderColor: c.danger }]} disabled={busy} onPress={remove}>
              {busy ? <ActivityIndicator color={c.danger} /> : <Trash size={20} color={c.danger} />}
              <Text style={[s.heading, { color: c.danger }]}>{busy ? '删除中…' : '确认删除'}</Text>
            </Tap>
          </View>
        </MealSheet>
      )}
    </Reveal>
  );
}

const styles = StyleSheet.create({
  card: {
    paddingHorizontal: 13, paddingTop: 7, paddingBottom: 12, gap: 4, borderWidth: 1.25, borderRadius: t.radius.note,
    boxShadow: [{ offsetX: 0, offsetY: 3, blurRadius: 7, color: 'rgba(56,51,44,0.10)' }],
  },
  cardHead: { flexWrap: 'wrap', paddingBottom: 4, marginBottom: 3 },
  identity: { gap: 7, flexShrink: 1 },
  title: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', flexShrink: 1, columnGap: 8 },
  calories: { marginLeft: 'auto', fontFamily: numberFont, fontSize: 18, fontWeight: '700' },
  item: { paddingHorizontal: 6 },
  food: { fontSize: t.size.row },
  summary: { maxHeight: 180, marginVertical: t.spacing.sheet },
  key: { minHeight: 44, minWidth: 44, alignItems: 'center', justifyContent: 'center' },
  check: { width: 22, height: 22, borderRadius: 11, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  underline: { width: 78, height: 4, borderRadius: 4, transform: [{ rotate: '-2deg' }] },
  bar: { borderTopWidth: 1, paddingVertical: 10, paddingHorizontal: t.spacing.page, alignItems: 'center' },
  delete: { minHeight: 50, width: '100%', maxWidth: 520, borderWidth: 1.5, borderRadius: 28, justifyContent: 'center' },
});
