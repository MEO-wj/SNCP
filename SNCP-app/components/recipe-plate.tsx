import { StyleSheet, Text, View } from 'react-native';
import { Bookmark, Dish } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { numberFont } from '@/hooks/use-journal';
import type { RecipePost } from '@/services/recipe-posts';

const { plateSage, plateStraw, plateClay, plateDusk, platePlum, plateOlive } = t.colors;
const plates = [plateSage, plateStraw, plateClay, plateDusk, platePlum, plateOlive];

export function RecipePlate({
  recipe,
  width,
  detail = false,
}: {
  recipe: RecipePost;
  width: number;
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
        <Text style={styles.serial}>{String(recipe.coverIndex + 1).padStart(2, '0')}</Text>
        <Dish name={recipe.name} size={width * 0.73} />
      </View>
      {detail && <Bookmark />}
    </View>
  );
}

const styles = StyleSheet.create({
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
