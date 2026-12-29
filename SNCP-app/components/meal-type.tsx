import { StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, G, Path } from 'react-native-svg';
import { Reveal, Tap } from '@/components/journal';
import { Squiggle } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { usePalette } from '@/hooks/use-palette';
import { mealLabels, type MealType } from '@/services/meals';

// 餐次选择与已存记录共用同一套线稿。纸色镂空，奶油黄只作局部套印。
export function MealSketch({ type, size = 48 }: { type: MealType; size?: number }) {
  const c = usePalette();
  const yellow = c.butter;
  const paper = c.sheet;
  return (
    <Svg width={size} height={size} viewBox="0 0 64 64" accessible={false}>
      <G stroke={c.ink} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" fill="none">
        {type === 'breakfast' && (
          <>
            <Circle cx="43" cy="28" r="12" fill={yellow} stroke="none" />
            <Path d="M29 28a12 12 0 0 1 24 0M41 10V5m10 9 4-5m-26 5-4-4m32 12 5-2M25 22l-5-2" />
            <Path d="M4 42 26 27Q32 20 44 24q14 4 9 12l-19 19-25-3q-6-1-5-10Z" fill={yellow} />
            <Path d="M4 43q1-6 16-14 7-9 19-7 15 2 10 10l-17 17L6 47q-3 0-2-4Z" fill={paper} />
            <Path d="M9 42q6-6 15-10 5-8 17-5M32 49l2 6m3-7 1 3m2-6 1 3m2-6 1 3" strokeWidth={1.35} />
            <Path d="m24 36 6-5 9 2-6 6z" fill={yellow} stroke="none" />
          </>
        )}
        {type === 'lunch' && (
          <>
            <Circle cx="49" cy="15" r="7" fill={yellow} stroke="none" />
            <Circle cx="47" cy="14" r="7" />
            <Path d="M47 4V1m8 6 2-2m0 10h4m-22-9-3-3m1 12h-4m22 7 2 3m-11-1-1 3" />
            <Path d="M7 38Q2 34 11 24l11-9q3-2 10 4l7 7-4 5L9 43Z" fill={paper} />
            <Path d="m8 34 2-5 13-11 9 6-6 6m-11-8-2-3 4-4 3 2" />
            <Path d="m5 42 48-7q0 20-9 22L12 55q-7 0-7-13Z" fill={yellow} />
            <Path d="M6 40q0-3 11-10 3-3 10-2l23 2q8 1 2 10l-5 7q-2 3-8 3l-30-2q-7 0-3-8Z" fill={paper} />
            <Path d="M10 44q0-6 6-6 0-6 6-5 4-4 8 1 6-2 7 4l-2 8Z" />
            <Path d="M32 46q-1-6 4-7 1-7 6-4 9-2 6 5l-5 6Z" fill={yellow} />
            <Path d="m20 39 1-1m5 4 1-1m-11 2 1-1m23-1 3-3M13 51l2 2m2-2 2 2" strokeWidth={1.35} />
          </>
        )}
        {type === 'dinner' && (
          <>
            <Path d="M43 5q-5 14 11 15A11 11 0 1 1 43 5Z" fill={yellow} />
            <Path d="m56 9 1.5 3.5L61 14l-3.5 1.5L56 19l-1.5-3.5L51 14l3.5-1.5Z" fill={yellow} strokeWidth={1.4} />
            <Path d="M12 29c-6-7 4-8 0-14m9 13c-6-5 5-8 1-17" />
            <Path d="m23 52 1 6q5 3 14 0l1-6" fill={paper} />
            <Path d="M6 38q2 18 24 18 22 0 25-18Z" fill={yellow} />
            <Path d="M6 38q2-5 8-5 1-5 8-4 6-6 12-1 9-2 11 4 7-1 10 6-21 9-49 0Z" fill={paper} />
            <Path d="m18 35 2-1m7 2 2-2m7 3 1-1m3-2 1 1m-29 9 4 4m1-3 4 4m1-3 3 3" strokeWidth={1.35} />
          </>
        )}
        {type === 'snack' && (
          <>
            <Path d="M39 13q-1 9 9 10-1 10 9 11-4 19-27 22Q5 55 8 34 12 13 39 13Z" fill={yellow} stroke="none" />
            <Path d="M37 10q-1 10 9 11-1 10 9 11-6 21-26 22Q5 55 6 34 11 11 37 10Zm-30 30q5 12 20 10 16-1 25-16" />
            <Path d="m17 29 3-3m8-5 2-1m1 14 2-2m8 6 2-2m-22 5 2-2" strokeWidth={3.6} />
            <Path d="m50 13 3-3 3 3-3 3Zm5 31 3-2 2 3-3 2Z" fill={yellow} />
            <Circle cx="48" cy="52" r="2" fill={yellow} />
          </>
        )}
      </G>
    </Svg>
  );
}

export function MealTypePicker({ value, onSelect, disabled }: {
  value: MealType | null;
  onSelect: (type: MealType) => void;
  disabled: boolean;
}) {
  const { c, s } = useJournal();
  return (
    <View style={{ gap: 10 }}>
      <Text style={s.section}>选择餐次</Text>
      <View style={s.between} accessibilityRole="radiogroup">
        {(Object.keys(mealLabels) as MealType[]).map(type => {
          const active = value === type;
          return (
            <Tap key={type} accessibilityLabel={mealLabels[type]} accessibilityRole="radio"
              accessibilityState={{ checked: active }} disabled={disabled}
              style={[s.fill, styles.choice]} onPress={() => onSelect(type)}>
              <MealSketch type={type} size={54} />
              <View style={styles.label}>
                {active && <Reveal style={[styles.marker, { backgroundColor: c.butter }]} />}
                <Text style={[s.heading, active && { color: t.colors.ink }]}>{mealLabels[type]}</Text>
              </View>
              <View style={{ height: 6 }}>
                {active && <Reveal><Squiggle color={c.ink} width={34} /></Reveal>}
              </View>
            </Tap>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  choice: { alignItems: 'center', gap: 3 },
  label: { alignItems: 'center', paddingHorizontal: 7, paddingVertical: 2 },
  marker: { ...StyleSheet.absoluteFillObject, borderRadius: 12 },
});
