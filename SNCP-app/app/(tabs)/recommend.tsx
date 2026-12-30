import { useCallback, useRef, useState, type PropsWithChildren } from 'react';
import { ActivityIndicator, Keyboard, Text, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Gesture, GestureDetector, GestureHandlerRootView } from 'react-native-gesture-handler';
import Animated, {
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { useFocusEffect } from 'expo-router';
import { MagnifyingGlass, X } from 'phosphor-react-native';

import { JournalHeader, LinkAction, Note, Page, Reveal, Tap } from '@/components/journal';
import { JournalInput } from '@/components/journal-input';
import { RecipeTile } from '@/components/recipe-tile';
import { fetchRefillStatus } from '@/services/recipes';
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
  onReady,
}: PropsWithChildren<{
  disabled: boolean;
  onRefresh: () => void;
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

  const cursor = useRef({ query: '', offset: 0, version: '', total: 0 });
  const [total, setTotal] = useState(0);
  const [done, setDone] = useState(false);
  const load = useCallback(async (search: string, offset = 0, resume = false) => {
    if (!token) return;
    Keyboard.dismiss();
    pending.current?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    pending.current = controller;
    setLoading(true);
    setErrorText('');
    setDone(false);
    setQuery(search);
    if (!resume) setRecipes([]);
    try {
      const page = async (afterRefill: boolean) => {
        const result = await recommendRecipes(token, {
          keyword: search, offset: afterRefill ? 0 : offset, recommendation_limit: batchSize,
          version: resume ? cursor.current.version : undefined, after_refill: afterRefill,
        }, signal);
        if (signal.aborted) return;
        setRecipes(mapLibraryRecipesToPosts(result.items));
        cursor.current = { query: search, offset: result.offset, version: result.version, total: result.total };
        setStart(result.offset);
        setTotal(result.total);
        setLoading(false);
        return result.refill?.job_id;
      };
      const job = await page(false);
      // 旧搜索或离开页面后终止等待。补库有变化才复查一次，下一次进入也会校验库版本。
      for (let i = 0; job && i < 60 && !signal.aborted; i++) {
        await new Promise(resolve => setTimeout(resolve, 5000));
        if (signal.aborted) break;
        const state = await fetchRefillStatus(token, job, signal);
        if (state.status === 'queued' || state.status === 'running') continue;
        if (state.changed && !signal.aborted) await page(true);
        break;
      }
    } catch (error) {
      if (!signal.aborted) setErrorText(error instanceof Error ? error.message : '推荐加载失败');
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [token, batchSize]);

  useFocusEffect(useCallback(() => {
    const { query, offset, version } = cursor.current;
    void load(query, offset, !!version);
    return () => pending.current?.abort();
  }, [load]));

  const nextBatch = () => {
    if (loading) return;
    if (start + recipes.length >= total) {
      setDone(true);
      return;
    }
    void load(query, start + recipes.length, true);
  };
  const visible = recipes.map((post, index) => ({ ...post, coverIndex: start + index }));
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
            <Text style={s.meta}>{ready ? '松开换一批' : done ? '没有更多了' : `共 ${total} 道`}</Text>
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
              <RecipeTile key={recipe.id} recipe={recipe} width={tileWidth} />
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
