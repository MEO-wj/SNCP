import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { Image } from 'expo-image';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRouter } from 'expo-router';

import { AmbientBackground } from '@/components/ambient-background';
import { BottomDock } from '@/components/bottom-dock';
import { RecipeCoverPlaceholder } from '@/components/recipe-cover-placeholder';
import { colors, Palette } from '@/constants/palette';
import { useAuthToken } from '@/hooks/use-auth-token';
import { usePalette } from '@/hooks/use-palette';
import { recommendRecipes } from '@/services/ai';
import {
  buildRecommendationPosts,
  cacheRecipePosts,
  getRecipeCover,
  hasRecipeCover,
  type RecipePost,
} from '@/services/recipe-posts';

export default function RecommendScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const palette = usePalette();
  const styles = useMemo(() => createStyles(palette), [palette]);

  const [keyword, setKeyword] = useState('');
  const [recipes, setRecipes] = useState<RecipePost[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorText, setErrorText] = useState('');

  const load = useCallback(
    async (nextKeyword: string) => {
      if (!token) {
        return;
      }
      setLoading(true);
      setErrorText('');
      try {
        const result = await recommendRecipes(token, {
          ai_enhance: true,
          keyword: nextKeyword || undefined,
        });
        const posts = buildRecommendationPosts(result.items || [], []);
        cacheRecipePosts(posts);
        setRecipes(posts);
      } catch (error) {
        console.error('[Recommend] load failed', error);
        setRecipes([]);
        setErrorText(error instanceof Error ? error.message : '推荐加载失败，请稍后重试。');
      } finally {
        setLoading(false);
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
    <SafeAreaView style={styles.safeArea}>
      <AmbientBackground variant="home" />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.searchRow}>
          <TextInput
            style={styles.searchInput}
            value={keyword}
            onChangeText={setKeyword}
            placeholder="输入关键词，比如高蛋白、早餐、低盐"
            placeholderTextColor={palette.stone400}
            returnKeyType="search"
            onSubmitEditing={() => void load(keyword)}
          />
          <Pressable style={styles.searchButton} onPress={() => void load(keyword)} disabled={loading}>
            <Text style={styles.searchButtonText}>{loading ? '加载中' : '搜索'}</Text>
          </Pressable>
        </View>

        {errorText ? <Text style={styles.errorText}>{errorText}</Text> : null}

        {loading && recipes.length === 0 ? (
          <Text style={styles.emptyText}>正在加载推荐结果...</Text>
        ) : recipes.length === 0 ? (
          <Text style={styles.emptyText}>当前没有匹配的推荐，可以换个关键词再试试。</Text>
        ) : (
          <View style={styles.recipeGrid}>
            {recipes.map((recipe) => (
              <View key={recipe.id} style={styles.recipeGridCell}>
                <Pressable style={styles.recipeCard} onPress={() => handleOpenRecipe(recipe)}>
                  {hasRecipeCover(recipe) ? (
                    <Image source={getRecipeCover(recipe)} style={styles.recipeCover} contentFit="cover" />
                  ) : (
                    <RecipeCoverPlaceholder compact title={recipe.name} />
                  )}
                  <View style={styles.recipeBody}>
                    <Text style={styles.recipeTitle} numberOfLines={2}>
                      {recipe.name}
                    </Text>
                    <Text style={styles.recipeSummary} numberOfLines={2}>
                      {recipe.summary}
                    </Text>
                  </View>
                </Pressable>
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      <BottomDock
        activeTab="recommend"
        onHome={() => router.navigate('/(tabs)')}
        onRecord={() => router.navigate('/(tabs)/record')}
        onRecommend={() => router.navigate('/(tabs)/recommend')}
        onProfile={() => router.navigate('/(tabs)/settings')}
      />
    </SafeAreaView>
  );
}

function createStyles(palette: Palette) {
  return StyleSheet.create({
    safeArea: {
      flex: 1,
      backgroundColor: colors.surface,
    },
    content: {
      paddingTop: 24,
      paddingHorizontal: 20,
      paddingBottom: 140,
      gap: 16,
    },
    searchRow: {
      flexDirection: 'row',
      gap: 10,
    },
    searchInput: {
      flex: 1,
      borderWidth: 1,
      borderColor: palette.stone200,
      borderRadius: 16,
      paddingHorizontal: 14,
      paddingVertical: 12,
      backgroundColor: palette.white,
      color: palette.stone800,
    },
    searchButton: {
      paddingHorizontal: 18,
      borderRadius: 16,
      backgroundColor: palette.gold500,
      justifyContent: 'center',
    },
    searchButtonText: {
      color: palette.white,
      fontWeight: '700',
    },
    errorText: {
      fontSize: 13,
      color: palette.imperial500,
    },
    emptyText: {
      fontSize: 14,
      lineHeight: 22,
      color: palette.stone500,
    },
    recipeGrid: {
      flexDirection: 'row',
      flexWrap: 'wrap',
      marginHorizontal: -6,
    },
    recipeGridCell: {
      width: '50%',
      paddingHorizontal: 6,
      marginBottom: 12,
    },
    recipeCard: {
      borderRadius: 18,
      overflow: 'hidden',
      borderWidth: 1,
      borderColor: palette.stone100,
      backgroundColor: palette.white,
    },
    recipeCover: {
      width: '100%',
      height: 112,
      backgroundColor: palette.stone100,
    },
    recipeBody: {
      paddingHorizontal: 12,
      paddingVertical: 10,
      gap: 6,
      minHeight: 96,
    },
    recipeTitle: {
      fontSize: 14,
      lineHeight: 20,
      fontWeight: '800',
      color: palette.stone850,
    },
    recipeSummary: {
      fontSize: 12,
      lineHeight: 18,
      color: palette.stone600,
    },
  });
}
