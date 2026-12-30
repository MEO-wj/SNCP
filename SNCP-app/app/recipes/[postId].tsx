import React, { useCallback, useEffect, useState } from 'react';
import { Linking, Text, useWindowDimensions, View } from 'react-native';
import { Image } from 'expo-image';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { CaretLeft, ArrowSquareOut } from 'phosphor-react-native';

import { Page, LinkAction, RoundKey, Reveal } from '@/components/journal';
import { RecipePlate } from '@/components/recipe-plate';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import {
  getCachedRecipePostById,
  getRecipeCover,
  hasRecipeCover,
  mapLibraryRecipesToPosts,
  type RecipePost,
} from '@/services/recipe-posts';
import { fetchRecipe, recipeInterest } from '@/services/recipes';

export default function RecipeDetailScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const { c, s } = useJournal();
  const { width } = useWindowDimensions();
  const params = useLocalSearchParams<{ postId?: string }>();
  const postId = typeof params.postId === 'string' ? params.postId : '';

  const [recipePost, setRecipePost] = useState<RecipePost | null>(null);
  const [failedCover, setFailedCover] = useState<string>();
  const [loading, setLoading] = useState(false);
  const [errorText, setErrorText] = useState('');

  const recipeId = Number(postId.replace(/^library-/, ''));
  const [favorite, setFavorite] = useState<boolean>();
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    setFavorite(undefined);
    if (token && recipeId) void recipeInterest(token, recipeId, 'POST')
      .then(result => { if (active) setFavorite(result.favorite); })
      .catch(() => { if (active) setErrorText('收藏状态加载失败'); });
    return () => { active = false; };
  }, [token, recipeId]);

  async function toggleFavorite() {
    if (!token || saving || favorite === undefined) return;
    setSaving(true);
    setErrorText('');
    try {
      const result = await recipeInterest(token, recipeId, favorite ? 'DELETE' : 'PUT');
      setFavorite(result.favorite);
    } catch {
      setErrorText('收藏操作失败，请稍后重试');
    } finally {
      setSaving(false);
    }
  }

  const loadRecipe = useCallback(async () => {
    if (!postId) {
      setRecipePost(null);
      setErrorText('未获取到食谱信息，请返回重试。');
      return;
    }

    const cachedRecipe = getCachedRecipePostById(postId);
    if (cachedRecipe) {
      setRecipePost(cachedRecipe);
      setErrorText('');
      return;
    }

    if (!token) {
      setRecipePost(null);
      setErrorText('登录状态失效，请返回重新登录。');
      return;
    }

    setLoading(true);
    setErrorText('');

    try {
      const { recipe } = await fetchRecipe(token, recipeId);
      setRecipePost(mapLibraryRecipesToPosts([recipe])[0]);
    } catch (error) {
      console.error('[RecipeDetail] load failed', error);
      setRecipePost(null);
      setErrorText(error instanceof Error ? error.message : '加载食谱详情失败');
    } finally {
      setLoading(false);
    }
  }, [postId, recipeId, token]);

  useEffect(() => {
    void loadRecipe();
  }, [loadRecipe]);

  const handleOpenSource = useCallback(async () => {
    if (!recipePost?.sourceUrl) {
      return;
    }
    try {
      await Linking.openURL(recipePost.sourceUrl);
    } catch (error) {
      console.error('[RecipeDetail] open source failed', error);
      setErrorText('来源链接暂时无法打开。');
    }
  }, [recipePost]);

  const sourceLabel = recipePost?.sourceProvider || '食谱库';

  return (
    <Page>
      <View style={[s.between, { marginBottom: 28 }]}>
        <RoundKey
          label="返回"
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/recommend'))}
        >
          <CaretLeft size={18} color={c.ink} />
        </RoundKey>
        {favorite === undefined ? <Text style={s.meta}>食谱详情</Text> : (
          <LinkAction label={saving ? '保存中…' : favorite ? '取消收藏' : '收藏食谱'} onPress={toggleFavorite} disabled={saving} />
        )}
        {recipePost?.sourceUrl ? (
          <RoundKey label="打开来源" onPress={handleOpenSource}>
            <ArrowSquareOut size={18} color={c.ink} />
          </RoundKey>
        ) : (
          <View style={{ width: t.control.roundKey }} />
        )}
      </View>
      {loading && <Text style={s.body}>正在加载食谱…</Text>}
      {!!errorText && <Text style={s.error}>{errorText}</Text>}
      {recipePost && (
        <Reveal style={{ gap: 20 }}>
          <View style={[s.row, { gap: 20, paddingHorizontal: 4 }]}>
            <RecipePlate recipe={recipePost} detail width={Math.min(136, width * 0.32)} />
            <View style={[s.fill, { gap: 8 }]}>
              <Text style={s.meta}>{[...new Set([recipePost.cuisine, sourceLabel])].join(' · ')}</Text>
              <Text style={[s.title, { fontSize: t.size.detail }]}>{recipePost.name}</Text>
              <Text style={s.body}>{recipePost.summary}</Text>
              {!!recipePost.tags.length && <Text style={s.meta}>{recipePost.tags.join(' · ')}</Text>}
            </View>
          </View>
          {!!recipePost.suitableFor.length && (
            <Text style={s.body}>适宜人群　{recipePost.suitableFor.join('、')}</Text>
          )}
          <View style={[s.between, s.rule, { paddingBottom: 10 }]}>
            <Text style={s.section}>食材清单</Text>
            <Text style={s.meta}>共 {recipePost.ingredients.length} 项</Text>
          </View>
          {!recipePost.ingredients.length && <Text style={s.body}>暂无具体食材，请参考食谱说明。</Text>}
          <View>
            {recipePost.ingredients.map((item, index) => (
              <View key={index} style={[s.between, s.rule, { paddingVertical: 10 }]}>
                <Text style={[s.heading, s.fill]}>{item.name}</Text>
                <Text style={[s.body, { maxWidth: '55%' }]}>
                  {item.amount?.replace(/(\d)\s*g\b/g, '$1 克').replace(/(\d)\s*ml\b/gi, '$1 毫升')}
                </Text>
              </View>
            ))}
          </View>
          <Text style={s.section}>制作步骤</Text>
          {!recipePost.steps.length && <Text style={s.body}>暂无具体步骤，请参考食谱说明。</Text>}
          {recipePost.steps.map((step, index) => (
            <View style={[s.row, { alignItems: 'flex-start' }]} key={index}>
              <View style={[s.key, { width: 24, height: 24, backgroundColor: c.paper }]}>
                <Text style={s.text}>{index + 1}</Text>
              </View>
              <Text style={[s.text, s.fill]}>{step}</Text>
            </View>
          ))}
          {hasRecipeCover(recipePost) && failedCover !== recipePost.coverUrl && (
            <Image
              source={getRecipeCover(recipePost)}
              onError={() => setFailedCover(recipePost.coverUrl)}
              contentFit="cover"
              accessibilityLabel={recipePost.name}
              style={{ width: '100%', aspectRatio: 1.8, borderRadius: 14 }}
            />
          )}
          {!!recipePost.sourceUrl && (
            <LinkAction
              label={recipePost.sourceProvider ? `查看来源 · ${recipePost.sourceProvider}` : '查看食谱来源'}
              onPress={handleOpenSource}
            />
          )}
        </Reveal>
      )}
    </Page>
  );
}
