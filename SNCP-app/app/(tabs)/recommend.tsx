import { useCallback, useEffect, useRef, useState, type PropsWithChildren } from 'react';
import { ActivityIndicator, Keyboard, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Gesture, GestureDetector, GestureHandlerRootView } from 'react-native-gesture-handler';
import Animated, {
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { useRouter } from 'expo-router';
import { MagnifyingGlass, X } from 'phosphor-react-native';

import { JournalHeader, LinkAction, Note, Page, Reveal, Tap } from '@/components/journal';
import { JournalInput } from '@/components/journal-input';
import { RecipePlate } from '@/components/recipe-plate';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import { recommendRecipes } from '@/services/ai';
import {
  buildRecommendationPosts,
  cacheRecipePosts,
  hasRecipeCover,
  mapLibraryRecipesToPosts,
  type RecipePost,
} from '@/services/recipe-posts';

const pullDistance = 56;

function PullBatch({
  children,
  disabled,
  onRefresh,
  onReady,
}: PropsWithChildren<{
  disabled: boolean;
  onRefresh: () => void;
  onReady: (ready: boolean) => void;
}>) {
  const reduce = useReducedMotion();
  const shift = useSharedValue(0);
  const motion = useAnimatedStyle(() => ({ transform: [{ translateY: shift.value }] }));
  // 以松手时的位移判定。回拉、向下起手或系统取消都不会换掉当前食谱。
  const pan = Gesture.Pan()
    .enabled(!disabled)
    .runOnJS(true)
    .activeOffsetY(-10)
    .failOffsetY(8)
    .failOffsetX([-24, 24])
    .onUpdate(({ translationY }) => {
      if (!reduce) shift.value = Math.max(-24, Math.min(0, translationY * 0.28));
      onReady(translationY <= -pullDistance);
    })
    .onEnd(({ translationY }, success) => {
      if (success && translationY <= -pullDistance) onRefresh();
    })
    .onFinalize(() => {
      shift.value = reduce ? 0 : withTiming(0, { duration: t.motion.release });
      onReady(false);
    });
  return (
    <GestureHandlerRootView>
      <GestureDetector gesture={pan} touchAction="pan-x">
        <Animated.View style={motion}>{children}</Animated.View>
      </GestureDetector>
    </GestureHandlerRootView>
  );
}

export default function RecommendScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const { c, s } = useJournal();
  const { width, height, fontScale } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const cols = width < 360 || fontScale > 1.2 ? 2 : 3;
  const gap = t.spacing.column;
  const tileWidth = Math.floor(
    (Math.min(width - insets.left - insets.right, 560) - 2 * t.spacing.page - (cols - 1) * gap) / cols,
  );
  const available = height - insets.top - Math.max(insets.bottom, 8) - 66;
  // 保持卡片原始比例，在较矮的屏幕上按一行换批。
  const gridHeight = available - 202 - Math.max(0, fontScale - 1) * 100;
  const rowHeight = tileWidth / 0.76 + 78 * fontScale;
  const rows = gridHeight >= 2 * rowHeight + 20 ? 2 : 1;
  const batchSize = rows * cols;
  const [ready, setReady] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const [keyword, setKeyword] = useState('');
  const [query, setQuery] = useState('');
  const [recipes, setRecipes] = useState<RecipePost[]>([]);
  const [start, setStart] = useState(0);
  const [loading, setLoading] = useState(false);
  const [errorText, setErrorText] = useState('');

  const load = useCallback(
    async (search: string, refreshSize = 0) => {
      if (!token) return;
      Keyboard.dismiss();
      pending.current?.abort();
      const request = new AbortController();
      pending.current = request;
      setLoading(true);
      setErrorText('');
      setQuery(search);
      if (!refreshSize) {
        setRecipes([]);
        setStart(0);
      }
      try {
        const result = await recommendRecipes(
          token,
          { ai_enhance: true, keyword: search || undefined },
          request.signal,
        );
        if (request.signal.aborted) return;
        const library = mapLibraryRecipesToPosts(
          result.server_recipes?.length ? result.server_recipes : result.recipes ?? [],
        );
        const recommendations = buildRecommendationPosts(result.items ?? [], library);
        const unique = [...new Map(recommendations.map((post) => [post.id, post])).values()];
        // 搜索保留全部命中。默认推荐只看有图的食谱，整批缺图时保留两道备选。
        const photos = unique.filter(hasRecipeCover);
        const posts = search ? unique : photos.length ? photos : unique.slice(0, 2);

        setRecipes((previous) => {
          // 缓存可能返回相同顺序。如果整批都放得下，轮换第一道以明确反馈刷新。
          if (posts.length <= refreshSize && posts.length > 1 && posts[0].id === previous[0]?.id) {
            return [...posts.slice(1), posts[0]];
          }
          return posts;
        });
        setStart(0);
      } catch (error) {
        if (!request.signal.aborted) {
          setErrorText(error instanceof Error ? error.message : '推荐加载失败，请稍后重试。');
        }
      } finally {
        if (!request.signal.aborted) setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void load('');
    const cancel = () => pending.current?.abort();
    return cancel;
  }, [load]);

  const nextBatch = () => {
    if (loading) return;
    Keyboard.dismiss();
    if (!errorText && start + batchSize < recipes.length) {
      setStart(start + batchSize);
    } else {
      void load(query, batchSize);
    }
  };
  const visible = recipes.slice(start, start + batchSize).map((post, index) => ({
    ...post,
    coverIndex: start + index,
  }));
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
        {loading ? (
          <ActivityIndicator color={c.ink} />
        ) : recipes.length ? (
          <Tap onPress={nextBatch} hitSlop={10} accessibilityLabel="换一批">
            <Text style={s.meta}>{ready ? '松开换一批' : `共 ${recipes.length} 道`}</Text>
          </Tap>
        ) : null}
      </View>
      {!!errorText && (
        <Text accessibilityRole="alert" style={s.error}>
          {errorText}
        </Text>
      )}
      {recipes.length ? (
        <PullBatch disabled={loading} onRefresh={nextBatch} onReady={setReady}>
          <Reveal
            key={visible.map((r) => r.id).join(',')}
            style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: gap, rowGap: 20 }}
          >
            {visible.map((recipe) => (
              <Tap
                key={recipe.id}
                style={{ width: tileWidth }}
                accessibilityLabel={recipe.name}
                onPress={() => {
                  cacheRecipePosts([recipe]);
                  router.push({ pathname: '/recipes/[postId]', params: { postId: recipe.id } });
                }}
              >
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
        </PullBatch>
      ) : errorText ? (
        <LinkAction label="重新加载" onPress={() => void load(query)} />
      ) : (
        !loading && (
          <Note title="没有找到食谱" book>
            <Text style={s.body}>换个食材或菜名再试试。</Text>
          </Note>
        )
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
