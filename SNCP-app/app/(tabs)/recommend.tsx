import { useCallback, useRef, useState, type PropsWithChildren } from 'react';
import { ActivityIndicator, Keyboard, Text, View } from 'react-native';
import { useRecipeGrid } from '@/hooks/use-recipe-grid';
import { Gesture, GestureDetector, GestureHandlerRootView } from 'react-native-gesture-handler';
import Animated, {
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { useFocusEffect } from 'expo-router';
import { useRecipePreview } from '@/hooks/use-recipe-preview';

import { JournalHeader, LinkAction, Note, Page, Reveal, Tap } from '@/components/journal';
import { RecipePrompt } from '@/components/recipe-prompt';
import { RecipeTile } from '@/components/recipe-tile';
import { waitForRecipeInteractions } from '@/services/recipes';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import { recommendRecipes } from '@/services/ai';
import {
  mapLibraryRecipesToPosts,
  type RecipePost,
} from '@/services/recipe-posts';

const pullDistance = 56;

function PullBatch({
  children,
  disabled,
  onRefresh,
  onDragging,
  onReady,
}: PropsWithChildren<{
  disabled: boolean;
  onRefresh: () => void;
  onDragging: (dragging: boolean) => void;
  onReady: (ready: boolean) => void;
}>) {
  const reduce = useReducedMotion();
  const shift = useSharedValue(0);
  const motion = useAnimatedStyle(() => ({ transform: [{ translateY: shift.value }] }));
  // 仅向下拖过阈值才判定换批，向上或横向滑动会提前失败，避免误触。
  const pan = Gesture.Pan()
    .enabled(!disabled)
    .runOnJS(true)
    .activeOffsetY(10)
    .failOffsetY(-8)
    .failOffsetX([-24, 24])
    .onStart(() => onDragging(true))
    .onUpdate(({ translationY }) => {
      if (!reduce) shift.value = Math.max(0, Math.min(24, translationY * 0.28));
      onReady(translationY >= pullDistance);
    })
    .onEnd(({ translationY }, success) => {
      if (success && translationY >= pullDistance) onRefresh();
    })
    .onFinalize(() => {
      shift.value = reduce ? 0 : withTiming(0, { duration: t.motion.release });
      onReady(false);
      // Web 松手后还会派发一次点击，等本帧结束再允许卡片跳转。
      requestAnimationFrame(() => onDragging(false));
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
  const token = useAuthToken();
  const { c, s } = useJournal();
  const { height, fontScale, insets, cols, gap, tileWidth } = useRecipeGrid();
  const available = height - insets.top - Math.max(insets.bottom, 8) - 66;
  // 为固定输入框和刷新提示留出空间，先收窄图版，再按一行换批。
  const compact = available < 370 + 2 * (tileWidth / 0.76 + 70 * fontScale);
  const gridHeight = available - (compact ? 330 : 370) - Math.max(0, fontScale - 1) * 100;
  const plateWidth = Math.floor((gridHeight / 2 - (compact ? 49 : 70) * fontScale) * 0.76);
  const rows = plateWidth >= tileWidth * 0.84 ? 2 : 1;
  const cardWidth = rows === 2 ? Math.min(plateWidth, tileWidth) : tileWidth;
  const batchSize = rows * cols;
  const dragging = useRef(false);
  const [ready, setReady] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const [keyword, setKeyword] = useState('');
  const [query, setQuery] = useState('');
  const [recipes, setRecipes] = useState<RecipePost[]>([]);
  const [start, setStart] = useState(0);
  const [loading, setLoading] = useState(false);
  const [localError, setLocalError] = useState('');
  const [job, setJob] = useState<number>();
  const [rotation, setRotation] = useState(0);
  const { previews, status, error } = useRecipePreview(token, job);
  const errorText = localError || error;
  const activity = status || (loading && query ? '正在思考中' : '');

  const cursor = useRef({ query: '', offset: 0, version: '', nextOffset: 0 });
  const load = useCallback(async (search: string, offset = 0, mode: 'start' | 'resume' | 'next' = 'start') => {
    if (!token) return;
    Keyboard.dismiss();
    pending.current?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    pending.current = controller;
    setLoading(true);
    setLocalError('');
    setQuery(search);
    if (mode === 'start') {
      cursor.current = { query: search, offset: 0, version: '', nextOffset: 0 };
      setJob(undefined);
      setRotation(0);
      setRecipes([]);
    }
    try {
      if (!search && mode !== 'resume') await waitForRecipeInteractions();
      if (signal.aborted) return;
      const result = await recommendRecipes(token, {
        keyword: search, offset, recommendation_limit: batchSize,
        version: mode === 'start' ? undefined : cursor.current.version,
        resume: mode === 'resume',
      }, signal);
      if (signal.aborted) return;
      setRecipes(mapLibraryRecipesToPosts(result.items));
      const nextOffset = result.next_offset ?? (result.has_more ? result.offset + result.items.length : 0);
      cursor.current = { query: search, offset: result.offset, version: result.version, nextOffset };
      setStart(result.offset);
      if (result.refill?.job_id) setJob(result.refill.job_id);
      if (result.refill?.status === 'failed') setLocalError('联网搜索暂不可用，请稍后重试。');
    } catch (error) {
      if (!signal.aborted) setLocalError(error instanceof Error ? error.message : '推荐加载失败');
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [token, batchSize]);

  useFocusEffect(useCallback(() => {
    const { query, offset, version } = cursor.current;
    void load(query, offset, version ? 'resume' : 'start');
    return () => pending.current?.abort();
  }, [load]));

  // 待审核食谱没有正式库游标。小批次内轮换展示，保留后端正式推荐的翻页顺序。
  const combined = recipes.length >= batchSize && previews.length
    ? [...recipes.slice(0, batchSize - 1), ...previews, ...recipes.slice(batchSize - 1)]
    : [...recipes, ...previews];
  const nextBatch = () => {
    if (loading) return;
    if (previews.length) {
      setRotation(previous => (previous + (combined.length > batchSize ? batchSize : 1)) % combined.length);
    }
    if (recipes.length) void load(query, cursor.current.nextOffset, 'next');
  };
  const first = rotation % Math.max(combined.length, 1);
  const visible = combined.slice(first).concat(combined.slice(0, first)).slice(0, batchSize)
    .map((post, index) => ({ ...post, coverIndex: start + index }));
  return (
    <Page
      tab
      contentStyle={{ paddingBottom: 10 }}
      footer={(
        <RecipePrompt
          value={keyword}
          active={!!query}
          status={activity}
          onChange={setKeyword}
          onSubmit={text => void load(text)}
        />
      )}
    >
      <JournalHeader title="推荐食谱" />
      <View style={[s.between, { marginBottom: 14 }]}>
        <Text style={s.section}>今天吃什么？</Text>
        {loading && !activity ? (
          <ActivityIndicator color={c.ink} />
        ) : visible.length ? (
          <Tap onPress={nextBatch} hitSlop={10} accessibilityLabel="换一批">
            <Text style={s.meta}>{ready ? '松开换一批' : '换一批'}</Text>
          </Tap>
        ) : null}
      </View>
      {!!errorText && (
        <Text accessibilityRole="alert" style={s.error}>
          {errorText}
        </Text>
      )}
      {visible.length ? (
        <PullBatch
          disabled={loading}
          onRefresh={nextBatch}
          onReady={setReady}
          onDragging={active => { dragging.current = active; }}
        >
          <Reveal
            key={visible.map((r) => r.id).join(',')}
            style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', columnGap: gap, rowGap: compact ? 14 : 20 }}
          >
            {visible.map((recipe) => (
              <RecipeTile key={recipe.id} recipe={recipe} width={cardWidth} compact={compact} canOpen={() => !dragging.current} />
            ))}
          </Reveal>
        </PullBatch>
      ) : errorText ? (
        <LinkAction label="重新加载" onPress={() => void load(query)} />
      ) : (
        !loading && !activity && (
          <Note title="没有找到食谱" book>
            <Text style={s.body}>{query ? '换个食材或菜名再试试。' : '暂时没有符合当前饮食限制的食谱。'}</Text>
          </Note>
        )
      )}
      {visible.length > 0 && (
        <View style={{ marginTop: compact ? 14 : 22 }}>
          <Note title="挑一道试试" book compact={compact}>
            <Text style={s.body}>
              点开看食材与做法<Text style={s.meta}> · 下拉换一批</Text>
            </Text>
          </Note>
        </View>
      )}
    </Page>
  );
}
