import { Image, StyleSheet, View } from 'react-native';
import { Coffee, CookingPot, Cookie, Egg, ForkKnife, Leaf } from 'phosphor-react-native';
import Svg, { Path } from 'react-native-svg';
import { butterHatch as t } from '@/constants/tokens';

const companion = require('@/assets/butter-hatch/companion.png');
const food = require('@/assets/butter-hatch/food.png');

// 坐标取自两张原稿。按原图比例裁切，跨页面复用同一份位图缓存。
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

const dishes = [
  /鱼/,
  /番茄.*蛋|西红柿.*蛋|炒蛋/,
  /包子|肉包|菜包|馒头/,
  /面条|面$|米粉/,
  /鸡胸|鸡排/,
  /粥|燕麦/,
];

// 没有对应线稿时用食材或餐具图标，避免给不相关的菜品配上同一道菜。
function dishIcon(name: string) {
  if (/汤|羹|炖|锅/.test(name)) return CookingPot;
  if (/蛋/.test(name)) return Egg;
  if (/菜|瓜|蔬|笋|菇|沙拉|果/.test(name)) return Leaf;
  if (/奶|茶|饮|汁|豆浆/.test(name)) return Coffee;
  if (/饼|糕|面包/.test(name)) return Cookie;
  return ForkKnife;
}

export function Dish({ name, size }: { name: string; size: number }) {
  const Icon = dishIcon(name);
  const index = dishes.findIndex((pattern) => pattern.test(name));
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size,
        overflow: 'hidden',
        backgroundColor: t.colors.sheet,
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {index < 0 ? (
        <View>
          <View
            style={{
              position: 'absolute',
              backgroundColor: t.colors.butter,
              borderRadius: size,
              width: size * 0.54,
              height: size * 0.54,
              top: 4,
              left: 4,
            }}
          />
          <Icon size={size * 0.56} color={t.colors.ink} />
        </View>
      ) : (
        <Image
          source={food}
          fadeDuration={0}
          resizeMode="stretch"
          style={{
            position: 'absolute',
            width: size * 3,
            height: size * 2,
            left: -(index % 3) * size,
            top: -Math.floor(index / 3) * size,
          }}
        />
      )}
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
