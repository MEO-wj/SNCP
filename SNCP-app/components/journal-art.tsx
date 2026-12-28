import { Image, StyleSheet, View } from 'react-native';
import Svg, { Path } from 'react-native-svg';
import { butterHatch as t } from '@/constants/tokens';

const companion = require('@/assets/butter-hatch/companion.png');

// 按原图比例裁切，跨页面复用同一份位图缓存。
const frames = {
  meal: [50, 15, 670, 490],
  camera: [776, 40, 690, 466],
  doctor: [158, 535, 445, 486],
  portrait: [252, 502, 250, 250],
  book: [780, 541, 682, 469],
} as const;

export function Sketch({
  name,
  width,
  paper = t.colors.paper,
}: {
  name: keyof typeof frames;
  width: number;
  paper?: string;
}) {
  const [x, y, w, h] = frames[name];
  const ratio = width / w;
  return (
    <View
      accessible={false}
      pointerEvents="none"
      style={{
        width,
        height: h * ratio,
        overflow: 'hidden',
        borderRadius: name === 'portrait' ? width : 16,
        backgroundColor: paper,
        isolation: 'isolate',
      }}
    >
      <View style={{ flex: 1, mixBlendMode: 'multiply' }}>
        <Image
          source={companion}
          resizeMode="stretch"
          fadeDuration={0}
          style={{
            position: 'absolute',
            width: 1536 * ratio,
            height: 1024 * ratio,
            left: -x * ratio,
            top: -y * ratio,
          }}
        />
      </View>
    </View>
  );
}

export function Bookmark() {
  return (
    <View pointerEvents="none" style={styles.ribbon}>
      <Svg width={24} height={42}>
        <Path d="M4 3h19v38l-9.5-8L4 41z" fill={t.colors.butter} />
        <Path d="M2 1h19v38l-9.5-8L2 39z" fill="none" stroke={t.colors.ink} strokeWidth={1.5} />
      </Svg>
    </View>
  );
}

export function Squiggle({ color, width = 22 }: { color: string; width?: number }) {
  return (
    <Svg width={width} height={6}>
      <Path
        d={`M1 3${'q2.5 -4 5 0t5 0'.repeat(Math.ceil(width / 10))}`}
        stroke={color}
        fill="none"
        strokeLinecap="round"
        strokeWidth={t.line.squiggle}
      />
    </Svg>
  );
}

const styles = StyleSheet.create({ ribbon: { position: 'absolute', top: -9, right: 18 } });
