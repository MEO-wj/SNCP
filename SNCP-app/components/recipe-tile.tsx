import { Text } from 'react-native';
import { useRouter } from 'expo-router';
import { Tap } from '@/components/journal';
import { RecipePlate } from '@/components/recipe-plate';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { cacheRecipePosts, type RecipePost } from '@/services/recipe-posts';

export function RecipeTile({ recipe, width }: { recipe: RecipePost; width: number }) {
  const router = useRouter();
  const { s } = useJournal();
  return (
    <Tap
      style={{ width }}
      accessibilityLabel={recipe.name}
      onPress={() => {
        cacheRecipePosts([recipe]);
        router.push({ pathname: '/recipes/[postId]', params: { postId: recipe.id } });
      }}
    >
      <RecipePlate recipe={recipe} width={width} />
      <Text style={[s.heading, { marginTop: 9, fontSize: t.size.item }]} numberOfLines={2}>
        {recipe.name}
      </Text>
      <Text style={[s.meta, { marginTop: 3 }]} numberOfLines={2}>
        {recipe.summary}
      </Text>
    </Tap>
  );
}
