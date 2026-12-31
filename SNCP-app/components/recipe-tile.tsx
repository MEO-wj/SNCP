import { Text } from 'react-native';
import { useRouter } from 'expo-router';
import { Tap } from '@/components/journal';
import { RecipePlate } from '@/components/recipe-plate';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { cacheRecipePosts, type RecipePost } from '@/services/recipe-posts';

export function RecipeTile({
  recipe,
  width,
  serial,
  compact = false,
  canOpen,
}: {
  recipe: RecipePost;
  width: number;
  serial?: number;
  compact?: boolean;
  canOpen?: () => boolean;
}) {
  const router = useRouter();
  const { s } = useJournal();
  return (
    <Tap
      style={{ width }}
      accessibilityLabel={recipe.preview ? `${recipe.name}，外部食谱` : recipe.name}
      onPress={() => {
        if (canOpen && !canOpen()) return;
        cacheRecipePosts([recipe]);
        router.push({ pathname: '/recipes/[postId]', params: { postId: recipe.id } });
      }}
    >
      <RecipePlate recipe={recipe} width={width} serial={serial} />
      <Text style={[s.heading, { marginTop: compact ? 5 : 9, fontSize: t.size.item }]} numberOfLines={compact ? 1 : 2}>
        {recipe.name}
      </Text>
      <Text style={[s.meta, { marginTop: 3 }]} numberOfLines={1}>
        {recipe.preview ? '外部食谱' : recipe.summary}
      </Text>
    </Tap>
  );
}
