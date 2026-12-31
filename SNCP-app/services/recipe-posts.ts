import { subscribeAuthToken } from '@/hooks/use-auth-token';
import { getApiBaseUrl } from '@/services/api';
import type { Recipe } from '@/types/recipe';

type RecipeIngredient = {
  name: string;
  amount?: string;
};

export type RecipePost = {
  id: string;
  preview: boolean;
  name: string;
  cuisine: string;
  tags: string[];
  suitableFor: string[];
  summary: string;
  ingredients: RecipeIngredient[];
  steps: string[];
  coverUrl?: string;
  sourceUrl?: string;
  sourceProvider?: string;
  coverIndex: number;
};

function normalizeText(value: string | undefined | null): string {
  return (value || '').trim();
}

function getApiOrigin() {
  return getApiBaseUrl().replace(/\/api\/?$/, '');
}

function normalizeCoverUrlForDisplay(value: string | undefined | null): string {
  const coverUrl = normalizeText(value);
  if (!coverUrl) {
    return '';
  }
  if (coverUrl.startsWith('data:image/')) return coverUrl;
  if (coverUrl.startsWith('/static/')) {
    return `${getApiOrigin()}${coverUrl}`;
  }

  try {
    const parsedCoverUrl = new URL(coverUrl);
    const apiUrl = new URL(getApiBaseUrl());
    // 反代返回的内置图片可能带有容器内网主机名，沿用 App 配置的 API 地址。
    if (parsedCoverUrl.pathname.startsWith('/static/recipe-covers/')) {
      return getApiOrigin() + parsedCoverUrl.pathname + parsedCoverUrl.search;
    }
    const isLocalStaticCover =
      parsedCoverUrl.pathname.startsWith('/static/') &&
      ['localhost', '127.0.0.1', '10.0.2.2'].includes(parsedCoverUrl.hostname);
    if (isLocalStaticCover) {
      parsedCoverUrl.protocol = apiUrl.protocol;
      parsedCoverUrl.host = apiUrl.host;
      return parsedCoverUrl.toString();
    }
  } catch {
    return coverUrl;
  }

  return coverUrl;
}

function normalizeTags(tags: string[] | undefined): string[] {
  return (tags || []).map((tag) => normalizeText(tag)).filter(Boolean);
}

function normalizeIngredients(ingredients: Recipe['ingredients'] | undefined): RecipeIngredient[] {
  return (ingredients || [])
    .map((item) => ({
      name: normalizeText(item?.name),
      amount: normalizeText(item?.amount),
    }))
    .filter((item) => item.name);
}

function normalizeSteps(steps: Recipe['steps'] | undefined): string[] {
  return (steps || []).map((step) => normalizeText(step)).filter(Boolean);
}

const RECIPE_POST_CACHE = new Map<string, RecipePost>();
// 预览仅供发起搜索的会话打开，不写本地存储，也不跨账号复用。
subscribeAuthToken(() => RECIPE_POST_CACHE.clear());

export function mapLibraryRecipesToPosts(recipes: Recipe[]): RecipePost[] {
  return recipes.map((recipe, index) => {
    const name = normalizeText(recipe.name);
    const cuisine = normalizeText(recipe.cuisine) || '家常';
    const tags = normalizeTags(recipe.tags);
    const suitableFor = normalizeTags(recipe.suitable_for);
    const steps = normalizeSteps(recipe.steps);
    const ingredients = normalizeIngredients(recipe.ingredients);

    return {
      id: recipe.review_id ? `preview-${recipe.review_id}` : `library-${recipe.id}`,
      preview: Boolean(recipe.review_id),
      name,
      cuisine,
      tags,
      suitableFor,
      summary: normalizeText(recipe.summary) || tags.slice(0, 3).join(' · '),
      ingredients,
      steps,
      coverIndex: index,
      coverUrl: normalizeCoverUrlForDisplay(recipe.cover_url) || undefined,
      sourceUrl: normalizeText(recipe.source_url) || undefined,
      sourceProvider: normalizeText(recipe.source_provider) || undefined,
    };
  });
}

export function getCachedRecipePostById(recipeId: string): RecipePost | undefined {
  return RECIPE_POST_CACHE.get(recipeId);
}

export function cacheRecipePosts(posts: RecipePost[]) {
  RECIPE_POST_CACHE.clear();
  posts.forEach((post) => {
    RECIPE_POST_CACHE.set(post.id, post);
  });
}

export function hasRecipeCover(recipe: Pick<RecipePost, 'coverUrl'>): boolean {
  return Boolean(recipe.coverUrl && recipe.coverUrl.trim());
}

export function getRecipeCover(recipe: Pick<RecipePost, 'coverUrl'>): { uri: string } | null {
  if (!hasRecipeCover(recipe)) {
    return null;
  }
  return { uri: normalizeCoverUrlForDisplay(recipe.coverUrl) };
}
