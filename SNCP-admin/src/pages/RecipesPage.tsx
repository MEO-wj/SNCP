// 公共食谱（服务端作用域）：列表、新增、编辑与删除

import Editor from '../components/Editor';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ImagePlus, LoaderCircle, Sparkles, Upload } from 'lucide-react';
import {
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react';
import {
  createServerRecipe,
  deleteServerRecipe,
  extractRecipeDraftFromImage,
  fetchServerRecipes,
  updateServerRecipe,
  updateRecipeReview,
} from '../api/admin';
import { Button, Card, ConfirmDialog, EmptyState, ErrorState, Field, LoadingState, PageHeader } from '../components/ui';
import { apiUrl } from '../api/client';
import { LayoutGrid, List } from 'lucide-react';
import ExternalRecipeSources from '../components/ExternalRecipeSources';
import RecipeCover from '../components/RecipeCover';
import RecipeReviews from '../components/RecipeReviews';
import RecipeFeaturesEditor from '../components/RecipeFeaturesEditor';
import type { AiRecipeDraft, Recipe, RecipeIngredient, RecipeFeatures, RecipePayload, RecipeReview } from '../types';

type FormState = {
  features: RecipeFeatures;
  name: string;
  cuisine: string;
  coverUrl: string;
  sourceUrl: string;
  sourceProvider: string;
  tagsText: string;
  suitableForText: string;
  stepsText: string;
  ingredients: RecipeIngredient[];
};

const EMPTY_INGREDIENT: RecipeIngredient = { name: '', amount: '' };
const MAX_IMAGE_BYTES = 6 * 1024 * 1024;
const SUPPORTED_IMAGE_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp']);

const EMPTY_FORM: FormState = {
  features: {},
  name: '',
  cuisine: '家常',
  coverUrl: '',
  sourceUrl: '',
  sourceProvider: '',
  tagsText: '',
  suitableForText: '',
  stepsText: '',
  ingredients: [{ ...EMPTY_INGREDIENT }],
};

function splitComma(value: string): string[] {
  return value
    .split(/[,，]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function splitLines(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formFromRecipe(recipe: Recipe | RecipeReview): FormState {
  const ingredients =
    (recipe.ingredients || []).filter((item) => item.name?.trim()).map((item) => ({ ...item, name: item.name || '', amount: item.amount || '' })) ||
    [];
  const { summary, aliases, cooking_methods, flavors, textures, meal_types, allergens, allergens_verified,
    nutrition_basis, nutrition_source, servings, serving_g, nutrition, food_category } = recipe;
  return {
    features: { summary, aliases, cooking_methods, flavors, textures, meal_types, allergens, allergens_verified,
    nutrition_basis, nutrition_source, servings, serving_g, nutrition, food_category },
    name: recipe.name || '',
    cuisine: recipe.cuisine || '家常',
    coverUrl: recipe.cover_url || '',
    sourceUrl: recipe.source_url || '',
    sourceProvider: recipe.source_provider || '',
    tagsText: (recipe.tags || []).join('，'),
    suitableForText: (recipe.suitable_for || []).join('，'),
    stepsText: (recipe.steps || []).join('\n'),
    ingredients: ingredients.length > 0 ? ingredients : [{ ...EMPTY_INGREDIENT }],
  };
}

function formToPayload(form: FormState, pendingReview: boolean) {
  const payload: RecipePayload = {
    ...form.features,
    name: form.name.trim(),
    cuisine: form.cuisine.trim() || '家常',
    // 待审封面只用于预览，不作为上传内容重新提交。
    ...(!pendingReview && {
      cover_url: form.coverUrl.trim() || null,
      source_url: form.sourceUrl.trim() || null,
      source_provider: form.sourceProvider.trim() || null,
    }),
    tags: splitComma(form.tagsText),
    suitable_for: splitComma(form.suitableForText),
    steps: splitLines(form.stepsText),
    ingredients: form.ingredients
      .map((item) => ({ ...item, name: item.name.trim(), amount: (item.amount || '').trim() }))
      .filter((item) => item.name),
  };
  return payload;
}

function readImageAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        resolve(reader.result);
        return;
      }
      reject(new Error('读取图片失败，请重新选择'));
    };
    reader.onerror = () => reject(new Error('读取图片失败，请重新选择'));
    reader.readAsDataURL(file);
  });
}

function applyAiDraft(form: FormState, draft: AiRecipeDraft, coverUrl: string): FormState {
  const ingredients = (draft.ingredients || [])
    .map((item) => ({ ...item, name: item.name?.trim() || '', amount: item.amount?.trim() || '' }))
    .filter((item) => item.name);
  const steps = (draft.steps || []).map((item) => item?.trim()).filter(Boolean) as string[];
  const tags = (draft.tags || []).map((item) => item?.trim()).filter(Boolean) as string[];
  const suitableFor = (draft.suitable_for || []).map((item) => item?.trim()).filter(Boolean) as string[];

  return {
    ...form,
    features: { ...form.features, allergens_verified: false },
    name: draft.name?.trim() || form.name,
    cuisine: draft.cuisine?.trim() || form.cuisine,
    coverUrl,
    sourceProvider: draft.source_provider?.trim() || 'AI识图生成',
    tagsText: tags.length > 0 ? tags.join('，') : form.tagsText,
    suitableForText: suitableFor.length > 0 ? suitableFor.join('，') : form.suitableForText,
    stepsText: steps.length > 0 ? steps.join('\n') : form.stepsText,
    ingredients: ingredients.length > 0 ? ingredients : form.ingredients,
  };
}

export default function RecipesPage() {
  const [grid, setGrid] = useState(true);
  const [cuisine, setCuisine] = useState('');
  const queryClient = useQueryClient();
  const [keyword, setKeyword] = useState('');
  const [editing, setEditing] = useState<Recipe | RecipeReview | 'new' | null>(null);
  const reviewing = editing && editing !== 'new' && 'review_id' in editing;
  const editorId = editing === 'new' ? 'new' : reviewing ? `review-${editing.review_id}` : editing?.id ?? null;
  const [deleting, setDeleting] = useState<Recipe | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [error, setError] = useState('');
  const [recognizing, setRecognizing] = useState(false);
  const [isDraggingImage, setIsDraggingImage] = useState(false);
  const [recognitionFeedback, setRecognitionFeedback] = useState<{
    tone: 'success' | 'error';
    message: string;
  } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const recognitionRequestRef = useRef(0);

  const { data, isLoading, isError, error: queryError, refetch } = useQuery({
    queryKey: ['server-recipes', keyword],
    queryFn: () => fetchServerRecipes(keyword || undefined),
  });

  const recipes = (data?.recipes ?? []).filter(recipe => !cuisine || recipe.cuisine === cuisine);
  const cuisines = Array.from(new Set((data?.recipes ?? []).map(recipe => recipe.cuisine).filter(Boolean)));

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['server-recipes'] });
  };

  // 内置默认食谱使用负 id（-1..-8），仅展示不可编辑删除，避免落到 404。
  const isManagedRecipe = (recipe: Recipe) => Number.isFinite(Number(recipe.id)) && Number(recipe.id) > 0;

  const saveMutation = useMutation({
    mutationFn: async (payload: RecipePayload) => {
      if (editing === 'new') await createServerRecipe(payload);
      else if (reviewing) await updateRecipeReview(editing.review_id, payload);
      else if (editing) await updateServerRecipe(Number(editing.id), payload);
    },
    onSuccess: () => {
      setEditing(null);
      setError('');
      if (reviewing) void queryClient.invalidateQueries({ queryKey: ['recipe-reviews'] });
      else invalidate();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : '保存失败');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (recipeId: number) => deleteServerRecipe(recipeId),
    onSuccess: () => {
      if (editing && editing !== 'new' && !reviewing && editing.id === deleting?.id) closeEditor();
      setDeleting(null);
      invalidate();
    },
    onError: (err) => {
      setDeleting(null);
      setError(err instanceof Error ? err.message : '删除失败');
    },
  });

  const openCreate = () => {
    recognitionRequestRef.current += 1;
    setForm({ ...EMPTY_FORM, ingredients: [{ ...EMPTY_INGREDIENT }] });
    setError('');
    setRecognitionFeedback(null);
    setRecognizing(false);
    setEditing('new');
  };

  const openEdit = (recipe: Recipe | RecipeReview) => {
    recognitionRequestRef.current += 1;
    setForm(formFromRecipe(recipe));
    setError('');
    setRecognitionFeedback(null);
    setRecognizing(false);
    setEditing(recipe);
  };

  const closeEditor = () => {
    if (saveMutation.isPending) return;
    recognitionRequestRef.current += 1;
    setEditing(null);
    setRecognizing(false);
    setRecognitionFeedback(null);
  };

  const recognizeCover = async (coverUrl: string) => {
    const normalizedUrl = coverUrl.trim();
    if (!normalizedUrl) {
      setRecognitionFeedback({ tone: 'error', message: '请先上传图片或填写封面图片地址' });
      return;
    }

    const requestId = recognitionRequestRef.current + 1;
    recognitionRequestRef.current = requestId;
    setRecognizing(true);
    setRecognitionFeedback(null);
    try {
      const result = await extractRecipeDraftFromImage(
        normalizedUrl.startsWith('data:image/')
          ? { image_base64: normalizedUrl }
          : { image_url: normalizedUrl },
      );
      if (recognitionRequestRef.current !== requestId) return;
      setForm((current) => applyAiDraft(current, result.recipe || {}, normalizedUrl));
      setRecognitionFeedback({
        tone: 'success',
        message: result.message || 'AI 已识别并回填食谱内容，请确认后保存。',
      });
    } catch (recognitionError) {
      if (recognitionRequestRef.current !== requestId) return;
      setRecognitionFeedback({
        tone: 'error',
        message: recognitionError instanceof Error
          ? `${recognitionError.message}；图片已保留，可手动填写或重新识别。`
          : 'AI 识别失败；图片已保留，可手动填写或重新识别。',
      });
    } finally {
      if (recognitionRequestRef.current === requestId) {
        setRecognizing(false);
      }
    }
  };

  const handleImageFile = async (file?: File) => {
    if (!file) return;
    if (!SUPPORTED_IMAGE_TYPES.has(file.type)) {
      setRecognitionFeedback({ tone: 'error', message: '仅支持 JPG、PNG 或 WebP 图片。' });
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setRecognitionFeedback({ tone: 'error', message: '图片不能超过 6MB，请压缩后重试。' });
      return;
    }

    const requestId = ++recognitionRequestRef.current;
    try {
      const coverUrl = await readImageAsDataUrl(file);
      if (requestId !== recognitionRequestRef.current) return;
      setForm((current) => ({ ...current, coverUrl }));
      await recognizeCover(coverUrl);
    } catch (fileError) {
      if (requestId !== recognitionRequestRef.current) return;
      setRecognitionFeedback({
        tone: 'error',
        message: fileError instanceof Error ? fileError.message : '读取图片失败，请重新选择。',
      });
    }
  };

  const handleFileInput = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    void handleImageFile(file);
  };

  const handleImageDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDraggingImage(false);
    void handleImageFile(event.dataTransfer.files?.[0]);
  };

  const handleSave = (event: FormEvent) => {
    event.preventDefault();
    if (!form.name.trim()) {
      setError('请填写食谱名称');
      return;
    }
    setError('');
    const payload = formToPayload(form, !!reviewing);
    if (reviewing && (!payload.ingredients?.length || !payload.steps?.length || !payload.summary?.trim())) {
      setError('待审核食谱必须包含食材、步骤和简介');
      return;
    }
    saveMutation.mutate(payload);
  };

  const updateIngredient = (index: number, key: keyof RecipeIngredient, value: string | number | null) => {
    setForm((current) => {
      const ingredients = current.ingredients.map((item, itemIndex) =>
        itemIndex === index ? { ...item, [key]: value } : item,
      );
      return { ...current, ingredients, features: { ...current.features, allergens_verified: false } };
    });
  };

  const addIngredient = () => {
    setForm((current) => ({ ...current, ingredients: [...current.ingredients, { ...EMPTY_INGREDIENT }] }));
  };

  const removeIngredient = (index: number) => {
    setForm((current) => ({
      ...current,
      features: { ...current.features, allergens_verified: false },
      ingredients: current.ingredients.filter((_, itemIndex) => itemIndex !== index),
    }));
  };

  return (
    <>
      <PageHeader title="公共食谱" actions={<Button onClick={openCreate} disabled={saveMutation.isPending}>＋ 新增食谱</Button>} />

      {error && !editing ? <div className="error-banner">{error}</div> : null}
      <div className={editing ? 'workbench editing' : 'workbench'}>
        <div className="catalog">

          <ExternalRecipeSources />
          <RecipeReviews editing={!!editing} onEdit={openEdit}>
            <div className="toolbar">
              <input
                type="text"
                placeholder="搜索食谱名称"
                value={keyword}
                onChange={(event) => setKeyword(event.target.value)}
              />
              <select aria-label="菜系" value={cuisine} onChange={event => setCuisine(event.target.value)}>
                <option value="">全部菜系</option>
                {cuisines.map(name => <option key={name}>{name}</option>)}
              </select>
              <div className="segmented-control">
                <button aria-label="卡片视图" aria-pressed={grid} className={grid ? 'active' : ''} onClick={() => setGrid(true)}><LayoutGrid size={17} /></button>
                <button aria-label="列表视图" aria-pressed={!grid} className={!grid ? 'active' : ''} onClick={() => setGrid(false)}><List size={17} /></button>
              </div>
              {(keyword || cuisine) && <Button variant="ghost" onClick={() => { setKeyword(''); setCuisine(''); }}>清空</Button>}
              <span>共 {recipes.length} 道</span>
            </div>
            <Card>
              {isLoading ? (
                <LoadingState text="正在加载公共食谱…" />
              ) : isError || !data ? (
                <ErrorState message={queryError instanceof Error ? queryError.message : '加载公共食谱失败'} onRetry={() => void refetch()} />
              ) : recipes.length === 0 ? (
                <EmptyState text="暂无匹配食谱。" />
              ) : grid ? (
                <div className="recipe-shelf">
                  {recipes.map((recipe, index) => (
                    <button key={recipe.id} type="button" className="recipe-book"
                      disabled={!isManagedRecipe(recipe) || saveMutation.isPending}
                      aria-pressed={editorId === recipe.id}
                      onClick={() => openEdit(recipe)}>
                      <span className="book-cover"><em>{String(index + 1).padStart(2, '0')}</em>
                        <RecipeCover url={recipe.cover_url} />
                      </span>
                      <strong>{recipe.name}</strong>
                      <small>{isManagedRecipe(recipe) ? recipe.cuisine || '家常' : '内置食谱'}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th className="table-index">编号</th>
                        <th>封面</th>
                        <th>名称</th>
                        <th>菜系</th>
                        <th>标签</th>
                        <th>适合人群</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recipes.map((recipe, index) => (
                        <tr key={String(recipe.id)}>
                          <td className="table-index">{index + 1}</td>
                          <td>
                            <RecipeCover url={recipe.cover_url} />
                          </td>
                          <td>
                            <div style={{ fontWeight: 700 }}>{recipe.name}</div>
                            <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{recipe.source_provider || ''}</div>
                          </td>
                          <td>{recipe.cuisine || '—'}</td>
                          <td>
                            <div className="tag-list">
                              {(recipe.tags || []).slice(0, 4).map((tag) => (
                                <span key={tag} className="pill">
                                  {tag}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td>
                            <div className="tag-list">
                              {(recipe.suitable_for || []).slice(0, 4).map((item) => (
                                <span key={item} className="pill">
                                  {item}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td>
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                              {isManagedRecipe(recipe) ? (
                                <>
                                  <Button variant="secondary" size="sm" disabled={saveMutation.isPending} onClick={() => openEdit(recipe)}>
                                    编辑
                                  </Button>
                                  <Button variant="danger" size="sm" onClick={() => setDeleting(recipe)}>
                                    删除
                                  </Button>
                                </>
                              ) : (
                                <span className="pill">内置食谱</span>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </RecipeReviews>

        </div>
        <Editor
          item={editorId}
          title={editing === 'new' ? '新增公共食谱' : reviewing ? '查看与编辑待审核食谱' : '编辑食谱'}
          onClose={closeEditor}
        >
          <form onSubmit={(e) => void handleSave(e)}>
            <div className="grid-2">
              <Field label="名称">
                <input
                  type="text"
                  value={form.name}
                  placeholder="例如：潮汕牛肉火锅"
                  onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                />
              </Field>
              <Field label="菜系" optional>
                <input
                  type="text"
                  value={form.cuisine}
                  placeholder="例如：家常、潮汕菜"
                  onChange={(event) => setForm((current) => ({ ...current, cuisine: event.target.value }))}
                />
              </Field>
            </div>
            {reviewing ? (
              <div className="review-preview">
                <RecipeCover url={form.coverUrl} />
                <div>
                  <strong>{form.sourceProvider || 'Cook1Cook'}</strong>
                  {form.sourceUrl.startsWith('https://cook1cook.com/') && (
                    <a target="_blank" rel="noreferrer" href={form.sourceUrl}>查看原食谱</a>
                  )}
                  <p>保存仅更新待审核内容，通过审核后才会发布。</p>
                </div>
              </div>
            ) : <>
              <Field label="食谱图片" optional hint="上传后会自动调用 AI 识别，并把名称、菜系、标签、食材和步骤回填到表单。">
                <div
                  className={`recipe-upload${isDraggingImage ? ' is-dragging' : ''}`}
                  onDragEnter={(event) => {
                    event.preventDefault();
                    setIsDraggingImage(true);
                  }}
                  onDragOver={(event) => event.preventDefault()}
                  onDragLeave={(event) => {
                    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                      setIsDraggingImage(false);
                    }
                  }}
                  onDrop={handleImageDrop}
                >
                  <input
                    ref={fileInputRef}
                    className="recipe-file-input"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={handleFileInput}
                  />
                  <div className="recipe-upload-preview">
                    {form.coverUrl ? (
                      <img src={form.coverUrl.startsWith('/static/') ? apiUrl(form.coverUrl) : form.coverUrl} alt="食谱图片预览" />
                    ) : (
                      <ImagePlus size={28} strokeWidth={1.7} aria-hidden="true" />
                    )}
                    {recognizing ? (
                      <div className="recipe-upload-loading" role="status">
                        <LoaderCircle className="spinner" size={22} />
                        <span>AI 识别中</span>
                      </div>
                    ) : null}
                  </div>
                  <div className="recipe-upload-copy">
                    <strong>{form.coverUrl ? '图片已就绪' : '上传食谱图片'}</strong>
                    <span>拖拽到这里，或从设备选择；支持 JPG、PNG、WebP，最大 6MB。</span>
                    <div className="recipe-upload-actions">
                      <Button variant="secondary" size="sm" onClick={() => fileInputRef.current?.click()} disabled={recognizing}>
                        <Upload size={14} />
                        {form.coverUrl ? '更换图片' : '选择图片'}
                      </Button>
                      {form.coverUrl ? (
                        <Button variant="ghost" size="sm" onClick={() => void recognizeCover(form.coverUrl)} disabled={recognizing}>
                          <Sparkles size={14} />
                          重新识别
                        </Button>
                      ) : null}
                    </div>
                  </div>
                </div>
                {recognitionFeedback ? (
                  <div className={`recipe-recognition-feedback ${recognitionFeedback.tone}`} role="status">
                    {recognitionFeedback.message}
                  </div>
                ) : null}
                <div className="recipe-cover-url">
                  <span>也可以直接填写图片地址</span>
                  <input
                    type="text"
                    inputMode="url"
                    pattern="https?://.+|/static/.+"
                    title="请输入图片链接或站内静态资源路径"
                    value={form.coverUrl.startsWith('data:image/') ? '' : form.coverUrl}
                    placeholder="https://example.com/cover.jpg"
                    onChange={(event) => {
                      recognitionRequestRef.current += 1;
                      setRecognizing(false);
                      setForm((current) => ({ ...current, coverUrl: event.target.value }));
                      setRecognitionFeedback(null);
                    }}
                  />
                </div>
              </Field>
              <div className="grid-2">
                <Field label="来源链接" optional>
                  <input
                    type="url"
                    value={form.sourceUrl}
                    placeholder="https://example.com/recipe"
                    onChange={(event) => setForm((current) => ({ ...current, sourceUrl: event.target.value }))}
                  />
                </Field>
                <Field label="来源提供方" optional>
                  <input
                    type="text"
                    value={form.sourceProvider}
                    placeholder="例如：AI识图生成、人工整理"
                    onChange={(event) => setForm((current) => ({ ...current, sourceProvider: event.target.value }))}
                  />
                </Field>
              </div>
            </>}
            <div className="grid-2">
              <Field label="标签" optional hint="用逗号分隔。">
                <input
                  type="text"
                  value={form.tagsText}
                  placeholder="低脂，高蛋白，快手菜"
                  onChange={(event) => setForm((current) => ({ ...current, tagsText: event.target.value }))}
                />
              </Field>
              <Field label="适合人群" optional hint="用逗号分隔。">
                <input
                  type="text"
                  value={form.suitableForText}
                  placeholder="老年人，控糖人群"
                  onChange={(event) => setForm((current) => ({ ...current, suitableForText: event.target.value }))}
                />
              </Field>
            </div>
            <Field label="食材" hint="每行填写名称与用量。">
              {form.ingredients.map((item, index) => (
                <div key={index}>
                  <div className="ingredient-row">
                  <input
                    type="text"
                    placeholder="食材名称"
                    value={item.name}
                    onChange={(event) => updateIngredient(index, 'name', event.target.value)}
                  />
                  <input
                    type="text"
                    placeholder="用量"
                    value={item.amount || ''}
                    onChange={(event) => updateIngredient(index, 'amount', event.target.value)}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => removeIngredient(index)}
                    disabled={form.ingredients.length <= 1}
                  >
                    ✕
                  </Button>
                  </div>
                  <div className="ingredient-row ingredient-meta">
                    <select aria-label="主辅料" value={item.role || 'main'}
                      onChange={(e) => updateIngredient(index, 'role', e.target.value)}>
                      <option value="main">主料</option>
                      <option value="other">辅料</option>
                    </select>
                    <input placeholder="标准食材 ID" value={item.food_id ?? ''}
                      onChange={(e) => updateIngredient(index, 'food_id', e.target.value || null)} />
                    <input type="number" min="0" step="any" placeholder="克重" value={item.weight_g ?? ''}
                      onChange={(e) => updateIngredient(index, 'weight_g', e.target.value ? Number(e.target.value) : null)} />
                  </div>
                </div>
              ))}
              <Button variant="secondary" size="sm" onClick={addIngredient}>
                + 添加食材
              </Button>
            </Field>
            <RecipeFeaturesEditor requireSummary={!!reviewing} value={form.features} onChange={(changes) =>
              setForm((current) => ({ ...current, features: { ...current.features, ...changes } }))} />
            <Field label="步骤" hint="每行一个步骤。">
              <textarea
                value={form.stepsText}
                placeholder={'牛肉切片腌制\n锅中烧水加入沙茶酱\n下入牛肉涮至变色即可'}
                onChange={(event) => setForm((current) => ({ ...current, stepsText: event.target.value }))}
              />
            </Field>
            {error && <div className="error-banner" role="alert">{error}</div>}
            <div className="dialog-actions">
              {editing && editing !== 'new' && !reviewing && <Button variant="danger" disabled={saveMutation.isPending} onClick={() => setDeleting(editing)}>删除</Button>}
              <Button variant="ghost" onClick={closeEditor} disabled={saveMutation.isPending}>
                取消
              </Button>
              <Button type="submit" disabled={saveMutation.isPending || recognizing}>
                {saveMutation.isPending ? '保存中…' : reviewing ? '保存修改' : '保存'}
              </Button>
            </div>
          </form>
        </Editor>
      </div>

      <ConfirmDialog
        open={deleting !== null}
        title="删除公共食谱"
        message={`确认删除食谱「${deleting ? deleting.name : ''}」？删除后所有用户将不再看到该食谱。`}
        confirmText="删除"
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (deleting) {
            deleteMutation.mutate(Number(deleting.id));
          }
        }}
        onCancel={() => setDeleting(null)}
      />
    </>
  );
}
