import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import { ForkKnife } from 'phosphor-react-native';
import { useReducedMotion } from 'react-native-reanimated';
import { Bookmark } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { numberFont } from '@/hooks/use-journal';
import { getRecipeCover, type RecipePost } from '@/services/recipe-posts';

const { plateSage, plateStraw, plateClay, plateDusk, platePlum, plateOlive } = t.colors;
const plates = [plateSage, plateStraw, plateClay, plateDusk, platePlum, plateOlive];

export function RecipeAvatar() {
  return (
    <View style={styles.avatar} accessible={false}>
      <ForkKnife color={t.colors.warmInk} size={20} />
    </View>
  );
}

function DishPhoto({ recipe, size }: { recipe: RecipePost; size: number }) {
  const reduce = useReducedMotion();
  const [failed, setFailed] = useState<string>();
  const cover = getRecipeCover(recipe);
  return (
    <View style={[styles.disc, { width: size, height: size }]}>
      {cover && failed !== cover.uri ? (
        <Image
          cachePolicy={recipe.preview ? 'none' : 'disk'}
          key={recipe.preview ? recipe.id : cover.uri}
          source={cover}
          contentFit="cover"
          transition={reduce ? 0 : t.motion.select}
          onError={() => setFailed(cover.uri)}
          style={StyleSheet.absoluteFill}
        />
      ) : (
        <RecipeAvatar />
      )}
    </View>
  );
}

export function RecipePlate({
  recipe,
  width,
  serial,
  detail = false,
}: {
  recipe: RecipePost;
  width: number;
  serial?: number;
  detail?: boolean;
}) {
  const { y, blur, opacity } = detail ? t.shadow.detail : t.shadow.plate;
  return (
    <View
      style={[
        styles.plate,
        {
          width,
          backgroundColor: plates[recipe.coverIndex % plates.length],
          boxShadow: [{ offsetX: 0, offsetY: y, blurRadius: blur, color: `rgba(56,51,44,${opacity})` }],
        },
        detail && styles.hero,
      ]}
    >
      <View style={styles.frame}>
        <Text style={styles.serial}>{serial ?? String(recipe.coverIndex + 1).padStart(2, '0')}</Text>
        <DishPhoto recipe={recipe} size={width * 0.73} />
      </View>
      {detail && <Bookmark />}
    </View>
  );
}

const styles = StyleSheet.create({
  avatar: {
    width: t.control.roundKey,
    height: t.control.roundKey,
    borderRadius: t.radius.pill,
    backgroundColor: t.colors.butter,
    justifyContent: 'center',
    alignItems: 'center',
  },
  disc: {
    borderRadius: t.radius.pill,
    overflow: 'hidden',
    backgroundColor: t.colors.sheet,
    alignItems: 'center',
    justifyContent: 'center',
  },
  plate: {
    aspectRatio: 0.76,
    padding: 5,
    borderWidth: 1,
    borderColor: '#22232224',
    borderRadius: t.radius.plate,
  },
  hero: { borderRadius: t.radius.detail, transform: [{ rotate: '-3deg' }] },
  frame: {
    flex: 1,
    borderWidth: 1,
    borderColor: '#22232280',
    borderRadius: 4,
    justifyContent: 'space-evenly',
    alignItems: 'center',
  },
  serial: { fontFamily: numberFont, fontStyle: 'italic', fontSize: 12, color: t.colors.ink },
});
