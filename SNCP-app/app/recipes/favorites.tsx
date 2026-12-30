import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';
import { useFocusEffect, useRouter } from 'expo-router';
import { CaretLeft, Heart } from 'phosphor-react-native';
import { useRecipeGrid } from '@/hooks/use-recipe-grid';

import { LinkAction, Page, RoundKey } from '@/components/journal';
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
  const { gap, tileWidth } = useRecipeGrid();
  const [items, setItems] = useState<RecipePost[]>([]);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const pending = useRef<AbortController | null>(null);

  const load = useCallback(() => {
    if (!token) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    void fetchFavorites(token, controller.signal).then(({ recipes }) => {
      if (controller.signal.aborted) return;
      setItems(mapLibraryRecipesToPosts(recipes));
      setState('ready');
    }).catch(() => {
      if (!controller.signal.aborted) setState('error');
    });
  }, [token]);

  useFocusEffect(useCallback(() => {
    load();
    return () => pending.current?.abort();
  }, [load]));

  return (
    <Page>
      <View style={[s.row, s.rule, { paddingBottom: 14, marginBottom: t.spacing.section }]}>
        <RoundKey label="返回" onPress={() => router.canGoBack() ? router.back() : router.replace('/settings')}>
          <CaretLeft size={18} color={c.ink} />
        </RoundKey>
        <Text accessibilityRole="header" style={s.title}>收藏食谱</Text>
      </View>
      {state === 'loading' && <ActivityIndicator color={c.ink} accessibilityLabel="正在加载收藏" />}
      {state === 'error' && (
        <View style={[s.between, { marginBottom: 20 }]}>
          <Text style={s.error} accessibilityRole="alert">收藏加载失败</Text>
          <LinkAction label="重新加载" onPress={() => {
            setState('loading');
            load();
          }} />
        </View>
      )}
      {state === 'ready' && !items.length && (
        <View style={{ alignItems: 'center', gap: 10, marginTop: 64 }}>
          <Heart size={32} color={c.secondary} />
          <Text style={s.heading}>还没有收藏食谱</Text>
          <Text style={s.body}>点一下食谱详情右上角的爱心，就能收藏到这里。</Text>
          <LinkAction label="去看推荐" onPress={() => router.replace('/recommend')} />
        </View>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: gap, rowGap: 20 }}>
        {items.map(recipe => <RecipeTile key={recipe.id} recipe={recipe} width={tileWidth} />)}
      </View>
    </Page>
  );
}
