import { useCallback, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect, useRouter } from 'expo-router';
import { CaretLeft, CaretRight } from 'phosphor-react-native';
import Animated, { useReducedMotion, withTiming, useAnimatedStyle } from 'react-native-reanimated';

import { Figures, LinkAction, Page, Reveal, RoundKey, Tap } from '@/components/journal';
import { Squiggle } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { useAuthToken } from '@/hooks/use-auth-token';
import { numberFont, useJournal } from '@/hooks/use-journal';
import { getMealTrend, type MealDay } from '@/services/meals';

const labels = { calories: '热量', protein: '蛋白质', fat: '脂肪', carbs: '碳水' };
type Metric = keyof typeof labels;
const metrics = Object.keys(labels) as Metric[];

function dateLabel(date: string) {
  const [year, month, day] = date.split('-').map(Number);
  return (year === new Date().getFullYear() ? '' : year + '年') + month + '月' + day + '日';
}

function formatAmount(value: number, metric: Metric) {
  return metric === 'calories' ? String(Math.round(value)) : String(Math.round(value * 10) / 10);
}

function Column({ fraction, selected }: { fraction: number; selected: boolean }) {
  const { c } = useJournal();
  const reduce = useReducedMotion();
  const animated = useAnimatedStyle(() => {
    const height = Math.max(3, fraction * 144);
    return { height: reduce ? height : withTiming(height, { duration: t.motion.enter }) };
  });
  return (
    <Animated.View
      style={[
        styles.column,
        { backgroundColor: selected ? c.butter : c.faint, borderColor: selected ? c.ink : 'transparent' },
        animated,
      ]}
    />
  );
}

const mealLabels: Record<string, string> = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐', snack: '加餐' };

function DayMeals({ day }: { day: MealDay }) {
  const { c, s } = useJournal();
  if (!day.records?.length) return null;
  return (
    <View style={{ gap: 12, marginTop: 10 }}>
      <Text style={s.heading}>{dateLabel(day.date)} · 餐食记录</Text>
      {day.records.map((meal) => (
        <View key={meal.meal_id} style={[s.sticker, { gap: 10 }]}>
          <View style={[s.between, s.rule, { paddingBottom: 10, flexWrap: 'wrap' }]}>
            <View style={s.row}>
              <Text style={s.heading}>{mealLabels[meal.meal_type] ?? '餐食'}</Text>
              <Text style={s.meta}>{meal.local_time}</Text>
            </View>
            {meal.totals && <Text style={[s.heading, { color: c.green }]}>{Math.round(meal.totals.calories)} 千卡</Text>}
          </View>
          {meal.items.map((item, i) => (
            <View key={i} style={s.between}>
              <Text style={[s.text, s.fill]}>{item.food_name || '未命名食物'}</Text>
              <Text style={s.body}>{item.weight_g == null ? '份量未记录' : `${item.weight_g} 克`}</Text>
            </View>
          ))}
        </View>
      ))}
    </View>
  );
}

function WeekChart({
  days,
  current,
  metric,
  setMetric,
}: {
  days: MealDay[];
  current: boolean;
  metric: Metric;
  setMetric: (metric: Metric) => void;
}) {
  const { c, s } = useJournal();
  const [index, setIndex] = useState(current ? 6 : Math.max(0, days.map((d) => !!d.meals).lastIndexOf(true)));
  const day = days[index];
  const totals = day.totals;
  const values = days.flatMap((d) => (d.totals ? [d.totals[metric]] : []));
  const average = values.reduce((a, b) => a + b, 0) / values.length;
  const maximum = Math.max(1, ...values);
  const unit = metric === 'calories' ? '千卡' : '克';
  const today = (i: number) => current && i === 6;
  return (
    <View style={{ gap: 16 }}>
      <View style={s.between}>
        <Text style={s.heading}>
          {today(index) ? '今天　' : ''}
          {dateLabel(day.date)}
        </Text>
        <Text style={s.body}>{day.meals ? '已记 ' + day.meals + ' 餐' : '未记录'}</Text>
      </View>
      <View style={[s.row, { minHeight: 56 }]}>
        {day.totals ? (
          <>
            <Text accessibilityLiveRegion="polite" style={[styles.amount, { color: c.ink }]}>
              {formatAmount(day.totals[metric], metric)}
            </Text>
            <Text style={s.heading}>{unit}</Text>
          </>
        ) : (
          <Text style={s.section}>这天还没有饮食记录</Text>
        )}
      </View>
      <View style={s.between}>
        {metrics.map((key) => (
          <Tap
            key={key}
            accessibilityState={{ selected: metric === key }}
            style={styles.metric}
            onPress={() => setMetric(key)}
          >
            <Text style={metric === key ? s.heading : s.body}>{labels[key]}</Text>
            {metric === key && <Squiggle width={36} color={c.ink} />}
          </Tap>
        ))}
      </View>
      <View style={{ flexDirection: 'row' }}>
        {[0, 0.5, 1].map((section) => (
          <View
            key={section}
            pointerEvents="none"
            style={[styles.guide, { top: 144 * section, borderColor: c.hairline }]}
          />
        ))}
        {days.map((d, i) => (
          <Tap
            key={d.date}
            style={styles.day}
            accessibilityState={{ selected: index === i }}
            accessibilityLabel={
              dateLabel(d.date) +
              (d.totals ? '，' + labels[metric] + formatAmount(d.totals[metric], metric) + unit : '，未记录')
            }
            onPress={() => setIndex(i)}
          >
            <View style={styles.track}>
              {d.totals ? (
                <Column fraction={d.totals[metric] / maximum} selected={index === i} />
              ) : (
                <Text style={s.meta}>—</Text>
              )}
            </View>
            <Text style={index === i ? s.heading : s.body}>{today(i) ? '今' : Number(d.date.slice(-2))}</Text>
            {index === i && <Squiggle width={22} color={c.ink} />}
          </Tap>
        ))}
      </View>
      <View style={[s.between, s.rule, { paddingBottom: 18 }]}>
        <Text style={s.body}>已记录 {values.length} 天</Text>
        <Text style={s.heading}>
          日均 {formatAmount(average, metric)} {unit}
        </Text>
      </View>
      {totals && (
        <Reveal key={day.date} style={{ gap: 12 }}>
          <Text style={s.heading}>当日营养</Text>
          <Figures
            items={metrics.slice(1).map((key) => [formatAmount(totals[key], key), labels[key] + '（克）'])}
          />
          {metric !== 'calories' && (
            <Text style={s.body}>当日热量　{formatAmount(totals.calories, 'calories')} 千卡</Text>
          )}
          <DayMeals day={day} />
        </Reveal>
      )}
    </View>
  );
}

export default function TrendScreen() {
  const { c, s } = useJournal();
  const router = useRouter();
  const token = useAuthToken();
  const [request, setRequest] = useState({ week: 0 });
  const { week } = request;
  const [metric, setMetric] = useState<Metric>('calories');
  const [days, setDays] = useState<MealDay[]>([]);
  const [failed, setFailed] = useState(false);

  useFocusEffect(
    useCallback(() => {
      if (!token) return;
      const controller = new AbortController();
      setFailed(false);
      setDays([]);
      getMealTrend(token, request.week, controller.signal)
        .then((result) => {
          if (!controller.signal.aborted) setDays(result);
        })
        .catch(() => {
          if (!controller.signal.aborted) setFailed(true);
        });
      return () => controller.abort();
    }, [token, request]),
  );

  return (
    <Page contentStyle={{ gap: 22 }}>
      <View style={s.between}>
        <RoundKey label="返回首页" onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))}>
          <CaretLeft size={18} color={c.ink} />
        </RoundKey>
        <Text accessibilityRole="header" style={s.title}>
          饮食趋势
        </Text>
        <View style={{ minWidth: 44 }}>
          {week > 0 && (
            <Tap hitSlop={8} onPress={() => setRequest({ week: 0 })}>
              <Text style={s.heading}>今天</Text>
            </Tap>
          )}
        </View>
      </View>
      <View style={[s.between, s.rule, { paddingBottom: 8 }]}>
        <Tap accessibilityLabel="前七天" style={styles.metric} onPress={() => setRequest({ week: week + 1 })}>
          <CaretLeft size={20} color={c.ink} />
        </Tap>
        <Text style={[s.body, { flexShrink: 1, textAlign: 'center' }]}>
          {days.length ? dateLabel(days[0].date) + ' 至 ' + dateLabel(days[6].date) : '每周饮食记录'}
        </Text>
        <Tap
          accessibilityLabel="后七天"
          style={styles.metric}
          disabled={!week}
          onPress={() => setRequest({ week: week - 1 })}
        >
          <CaretRight size={20} color={c.ink} />
        </Tap>
      </View>
      {failed ? (
        <View style={styles.empty}>
          <Text style={s.body}>暂时无法读取饮食记录</Text>
          <LinkAction label="重新加载" onPress={() => setRequest({ week })} />
        </View>
      ) : !days.length ? (
        <ActivityIndicator color={c.ink} />
      ) : (
        <Reveal key={days[0].date} sheet style={{ gap: 24 }}>
          {days.some((d) => d.totals) ? (
            <WeekChart days={days} current={!week} metric={metric} setMetric={setMetric} />
          ) : (
            <View style={styles.empty}>
              <Text style={s.section}>这七天还没有记录</Text>
              <Text style={s.body}>可以翻看前七天的饮食记录。</Text>
            </View>
          )}
        </Reveal>
      )}
    </Page>
  );
}

const styles = StyleSheet.create({
  amount: { fontFamily: numberFont, fontSize: 44, fontWeight: '700' },
  guide: { position: 'absolute', width: '100%', borderTopWidth: 1 },
  metric: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center', gap: 3 },
  day: { flex: 1, minHeight: 192, alignItems: 'center', gap: 5 },
  track: { height: 144, justifyContent: 'flex-end', alignItems: 'center', width: '100%' },
  column: { width: '54%', maxWidth: 28, borderWidth: 1.5, borderTopLeftRadius: 6, borderTopRightRadius: 6 },
  empty: { paddingVertical: 80, alignItems: 'center', gap: 14 },
});
