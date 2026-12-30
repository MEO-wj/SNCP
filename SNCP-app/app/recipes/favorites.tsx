import { useCallback, useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';
import { useFocusEffect, useRouter } from 'expo-router';
import { CaretLeft } from 'phosphor-react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Page, RoundKey } from '@/components/journal';
import { RecipeTile } from '@/components/recipe-tile';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import { mapLibraryRecipesToPosts, type RecipePost } from '@/services/recipe-posts';
import { fetchFavorites } from '@/services/recipes';

export default function Favorites() {
  const token = useAuthToken();
  const router = useRouter();
  const { c, s } = useJournal();
  const { width } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const gap = t.spacing.column;
  const tileWidth = Math.floor((Math.min(width - insets.left - insets.right, 560) - 2 * t.spacing.page - gap) / 2);
  const [items, setItems] = useState<RecipePost[]>([]);
  const [message, setMessage] = useState('正在加载…');
  useFocusEffect(useCallback(() => {
    let active = true;
    if (token) void fetchFavorites(token).then(({ recipes }) => {
      if (!active) return;
      setItems(mapLibraryRecipesToPosts(recipes));
      setMessage(recipes.length ? '' : '还没有收藏食谱');
    }).catch(() => {
      if (active) setMessage('收藏加载失败，请稍后重试');
    });
    return () => { active = false; };
  }, [token]));
  return (
    <Page>
      <View style={[s.row, { marginBottom: 24 }]}>
        <RoundKey label="返回" onPress={() => router.back()}><CaretLeft size={18} color={c.ink} /></RoundKey>
        <Text style={s.meta}>收藏食谱</Text>
      </View>
      {!!message && <Text style={s.body}>{message}</Text>}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: gap, rowGap: 20 }}>
        {items.map(recipe => <RecipeTile key={recipe.id} recipe={recipe} width={tileWidth} />)}
      </View>
    </Page>
  );
}
