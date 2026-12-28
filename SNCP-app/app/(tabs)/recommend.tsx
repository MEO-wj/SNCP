import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Keyboard, Text, useWindowDimensions, View } from 'react-native';
import { JournalInput } from '@/components/journal-input';
import { useRouter } from 'expo-router';
import { MagnifyingGlass, X } from 'phosphor-react-native';
import { JournalHeader, LinkAction, Note, Page, Reveal, Tap } from '@/components/journal';
import { RecipePlate } from '@/components/recipe-plate';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import { recommendRecipes } from '@/services/ai';
import { buildRecommendationPosts, cacheRecipePosts, type RecipePost } from '@/services/recipe-posts';

export default function RecommendScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const { c, s } = useJournal();
  const { width, fontScale } = useWindowDimensions();
  const cols = width < 360 || fontScale > 1.2 ? 2 : 3;
  const gap = t.spacing.column;
  const tileWidth = Math.floor((Math.min(width, 560) - 2 * t.spacing.page - (cols - 1) * gap) / cols);
  const sequence = useRef(0);
  const [keyword, setKeyword] = useState('');
  const [recipes, setRecipes] = useState<RecipePost[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorText, setErrorText] = useState('');

  const load = useCallback(
    async (nextKeyword: string) => {
      if (!token) {
        return;
      }
      Keyboard.dismiss();
      const request = ++sequence.current;
      setLoading(true);
      setErrorText('');
      try {
        const result = await recommendRecipes(token, {
          ai_enhance: true,
          keyword: nextKeyword || undefined,
        });
        if (request !== sequence.current) return;
        const posts = buildRecommendationPosts(result.items || [], []);
        cacheRecipePosts(posts);
        setRecipes(posts);
      } catch (error) {
        if (request !== sequence.current) return;
        console.error('[Recommend] load failed', error);
        setRecipes([]);
        setErrorText(error instanceof Error ? error.message : '推荐加载失败，请稍后重试。');
      } finally {
        if (request === sequence.current) setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    // 首次进入加载默认推荐。
    void load('');
  }, [load]);

  const handleOpenRecipe = useCallback(
    (recipe: RecipePost) => {
      router.push({
        pathname: '/recipes/[postId]',
        params: { postId: recipe.id },
      });
    },
    [router],
  );

  return (
    <Page tab>
      <JournalHeader title="推荐食谱" />
      <View style={[s.row, s.rule]}>
        <MagnifyingGlass color={c.secondary} size={20} />
        <JournalInput
          accessibilityLabel="搜索食谱"
          placeholder="搜索食谱，比如早餐、低盐"
          placeholderTextColor={c.secondary}
          style={[s.input, s.fill]}
          value={keyword}
          onChangeText={setKeyword}
          returnKeyType="search"
          onSubmitEditing={() => void load(keyword.trim())}
        />
        {!!keyword && (
          <Tap
            accessibilityLabel="清空搜索"
            hitSlop={8}
            onPress={() => {
              setKeyword('');
              void load('');
            }}
          >
            <X size={17} color={c.secondary} />
          </Tap>
        )}
        <Tap hitSlop={6} onPress={() => void load(keyword.trim())}>
          <Text style={s.heading}>搜索</Text>
        </Tap>
      </View>
      <View style={[s.between, { marginTop: 26, marginBottom: 16 }]}>
        <Text style={s.section}>今天吃什么？</Text>
        {loading ? <ActivityIndicator color={c.ink} /> : <Text style={s.meta}>共 {recipes.length} 道</Text>}
      </View>
      {errorText ? (
        <View>
          <Text style={s.error}>{errorText}</Text>
          <LinkAction label="重新加载" onPress={() => void load(keyword.trim())} />
        </View>
      ) : !loading && !recipes.length ? (
        <Note title="没有找到食谱" book>
          <Text style={s.body}>换个食材或菜名再试试。</Text>
        </Note>
      ) : (
        <Reveal
          key={recipes.map((r) => r.id).join(',')}
          style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: gap, rowGap: 20 }}
        >
          {recipes.map((recipe) => (
            <Tap key={recipe.id} style={{ width: tileWidth }} onPress={() => handleOpenRecipe(recipe)}>
              <RecipePlate recipe={recipe} width={tileWidth} />
              <Text style={[s.heading, { marginTop: 9, fontSize: t.size.item }]} numberOfLines={2}>
                {recipe.name}
              </Text>
              <Text style={[s.meta, { marginTop: 3 }]} numberOfLines={2}>
                {recipe.summary}
              </Text>
            </Tap>
          ))}
        </Reveal>
      )}
      {recipes.length > 0 && (
        <View style={{ marginTop: 26 }}>
          <Note title="挑一道试试" book>
            <Text style={s.body}>点开食谱，看看食材和做法。</Text>
          </Note>
        </View>
      )}
    </Page>
  );
}
