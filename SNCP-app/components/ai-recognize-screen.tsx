import React, { useCallback, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  BackHandler,
  Keyboard,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
  type LayoutChangeEvent,
} from 'react-native';
import { Image as ExpoImage } from 'expo-image';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useFocusEffect } from 'expo-router';
import * as ImagePicker from 'expo-image-picker';
import {
  Camera,
  CaretDown,
  CaretLeft,
  CheckCircle,
  Image as ImageIcon,
  Plus,
  Trash,
  X,
} from 'phosphor-react-native';
import Svg, { Path } from 'react-native-svg';
import { JournalInput } from '@/components/journal-input';
import {
  Figures,
  JournalHeader,
  LinkAction,
  Note,
  Page,
  Primary,
  Reveal,
  RoundKey,
  Tap,
} from '@/components/journal';
import { Sketch } from '@/components/journal-art';
import { FoodPicker, MealSheet, WeightPicker } from '@/components/meal-picker';
import { MealTypePicker } from '@/components/meal-type';
import {
  FOOD_CATALOG,
  FOOD_CATEGORIES,
  type FoodCategory,
  type FoodCatalogItem,
} from '@/constants/food-catalog';
import { useJournal } from '@/hooks/use-journal';
import { useAuthToken } from '@/hooks/use-auth-token';
import { analyzeNutrition, recognizeFoods } from '@/services/ai';
import { createMeal, mealLabels, type MealType } from '@/services/meals';
import type { AiNutritionResult, AiRecognitionResult, AiRecognizedItem } from '@/types/ai';
import { formatNutritionValue, scaleNutrition, sumNutritionValues } from '@/utils/nutrition';

const FOOD_CATEGORY_LABELS: Record<FoodCategory, string> = FOOD_CATEGORIES.reduce(
  (acc, item) => ({ ...acc, [item.value]: item.label }),
  {} as Record<FoodCategory, string>,
);

type PickedImage = { uri: string; base64?: string | null; width?: number; height?: number };
type EditableRecognitionItem = AiRecognizedItem & { local_id: string };
type StageSize = { width: number; height: number };
type Picker =
  | { type: 'food'; target: string; category: FoodCategory }
  | { type: 'weight'; item: EditableRecognitionItem };

const EMPTY_TOTALS = { calories: 0, protein: 0, fat: 0, carbs: 0, fiber: 0, sodium: 0, sugar: 0 };

function nextLocalId(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

function buildEditableItems(items: AiRecognitionResult['items']): EditableRecognitionItem[] {
  return items.map((item, index) => ({
    ...item,
    local_id: `${item.canonical_name || item.food_name || item.name || 'food'}-${index}-${Date.now()}`,
  }));
}

function resolveFoodByCanonicalName(value?: string | null) {
  return FOOD_CATALOG.find((item) => item.id === value) ?? null;
}

function resolveImageAspectRatio(
  recognition: AiRecognitionResult,
  pickedImage: PickedImage | null,
): number {
  const width = recognition.image_width || pickedImage?.width || 0;
  const height = recognition.image_height || pickedImage?.height || 0;
  // 缺少尺寸信息时回退到常见餐盘照片比例，保证图片区域仍可展示。
  return width > 0 && height > 0 ? width / height : 4 / 3;
}

function isValidBbox(bbox: AiRecognizedItem['bbox']): bbox is [number, number, number, number] {
  if (!Array.isArray(bbox) || bbox.length !== 4) return false;
  const [x1, y1, x2, y2] = bbox;
  return [x1, y1, x2, y2].every((value) => Number.isFinite(value)) && x2 > x1 && y2 > y1;
}

function createEditableRecognitionItem(
  food: FoodCatalogItem,
  overrides?: Partial<EditableRecognitionItem>,
): EditableRecognitionItem {
  return {
    local_id: overrides?.local_id || nextLocalId(food.id),
    canonical_name: food.id,
    name: food.name,
    food_name: food.name,
    display_name: food.name,
    category: food.category,
    food_category: FOOD_CATEGORY_LABELS[food.category],
    confidence: overrides?.confidence ?? null,
    weight_g: overrides?.weight_g ?? food.defaultWeightG,
    source: overrides?.source ?? 'manual',
    nutrition: food.nutritionPer100g,
    matched: true,
    notes: overrides?.notes ?? null,
  };
}

export default function AIRecognizeScreen() {
  const { c, s } = useJournal();
  const { width, height } = useWindowDimensions();
  const token = useAuthToken();
  const recognizeLockRef = useRef(false);

  const [pickedImage, setPickedImage] = useState<PickedImage | null>(null);
  const [stageSize, setStageSize] = useState<StageSize | null>(null);
  const [hintText, setHintText] = useState('');
  const [recognition, setRecognition] = useState<AiRecognitionResult | null>(null);
  const [editableItems, setEditableItems] = useState<EditableRecognitionItem[]>([]);
  const [hasEdits, setHasEdits] = useState(false);
  const [pendingResult, setPendingResult] = useState<AiRecognitionResult | null>(null);
  const [analysis, setAnalysis] = useState<AiNutritionResult | null>(null);
  const [analysisDirty, setAnalysisDirty] = useState(false);
  const [busyMode, setBusyMode] = useState<'library' | 'camera' | 'recognize' | 'save' | 'analysis' | null>(
    null,
  );
  const [errorText, setErrorText] = useState('');

  const [picker, setPicker] = useState<Picker | null>(null);
  const [mealType, setMealType] = useState<MealType | null>(null);
  const [review, setReview] = useState(false);
  const [saved, setSaved] = useState(false);
  const busy = busyMode !== null;
  const insight = analysis?.ai?.analysis;
  const openInput = useCallback(() => {
    setReview(false);
    setErrorText('');
  }, []);
  useFocusEffect(
    useCallback(() => {
      if (!review) return;
      const handler = BackHandler.addEventListener('hardwareBackPress', () => {
        if (!busy) openInput();
        return true;
      });
      return () => handler.remove();
    }, [review, busy, openInput]),
  );

  const recognitionTotals = useMemo(
    () =>
      editableItems.length
        ? editableItems.reduce(
            (acc, item) => sumNutritionValues(acc, scaleNutrition(item.nutrition, item.weight_g)),
            EMPTY_TOTALS,
          )
        : null,
    [editableItems],
  );
  const providerLabel = useMemo(() => {
    switch (recognition?.recognition_path) {
      case 'vision':
        return '视觉复核';
      case 'catalog':
        return '食物目录';
      case 'text':
        return '文字解析';
      case 'yolo':
        return '本地识别';
      case 'review_failed':
        return '请手动核对';
      default:
        return '智能识别';
    }
  }, [recognition?.recognition_path]);

  function resetRecognitionState() {
    setRecognition(null);
    setHasEdits(false);
    setMealType(null);
    setPendingResult(null);
    setEditableItems([]);
    setAnalysis(null);
    setAnalysisDirty(false);
    setReview(false);
    setPicker(null);
  }

  function markAsEdited(updater: (prev: EditableRecognitionItem[]) => EditableRecognitionItem[]) {
    setHasEdits(true);
    setEditableItems(updater);
    setErrorText('');
    setAnalysisDirty(true);
  }

  async function refreshNutritionAnalysis(items: EditableRecognitionItem[]) {
    if (!token || items.length === 0) {
      setAnalysis(null);
      setAnalysisDirty(false);
      return;
    }
    const nutritionResult = await analyzeNutrition(
      token,
      items.map((item) => ({
        food_name: item.food_name || item.name,
        food_category: item.food_category,
        weight_g: item.weight_g,
        source: item.source || 'ai',
        nutrition: item.nutrition || {},
      })),
    );
    setAnalysis(nutritionResult);
    setAnalysisDirty(false);
  }

  async function pickFromLibrary() {
    setErrorText('');
    setSaved(false);
    setBusyMode('library');
    try {
      const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!permission.granted) {
        setErrorText('没有相册权限，无法读取图片。');
        return;
      }
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'],
        quality: 0.7,
        base64: true,
        allowsEditing: false,
      });
      if (!result.canceled && result.assets[0]) {
        setPickedImage({
          uri: result.assets[0].uri,
          base64: result.assets[0].base64,
          width: result.assets[0].width,
          height: result.assets[0].height,
        });
        resetRecognitionState();
      }
    } catch (error) {
      console.error('[AI] pick image failed', error);
      setErrorText('读取图片失败，请稍后重试。');
    } finally {
      setBusyMode(null);
    }
  }

  async function pickFromCamera() {
    setErrorText('');
    setSaved(false);
    setBusyMode('camera');
    try {
      const permission = await ImagePicker.requestCameraPermissionsAsync();
      if (!permission.granted) {
        setErrorText('没有相机权限，无法拍照识别。');
        return;
      }
      const result = await ImagePicker.launchCameraAsync({
        mediaTypes: ['images'],
        quality: 0.7,
        base64: true,
        allowsEditing: false,
        cameraType: ImagePicker.CameraType.back,
      });
      if (!result.canceled && result.assets[0]) {
        setPickedImage({
          uri: result.assets[0].uri,
          base64: result.assets[0].base64,
          width: result.assets[0].width,
          height: result.assets[0].height,
        });
        resetRecognitionState();
      }
    } catch (error) {
      console.error('[AI] camera failed', error);
      setErrorText('拍照失败，请稍后重试。');
    } finally {
      setBusyMode(null);
    }
  }

  function applyResult(result: AiRecognitionResult) {
    setPendingResult(null);
    setHasEdits(false);
    setRecognition(result);
    setEditableItems(buildEditableItems(result.items));
    setAnalysis(null);
    setAnalysisDirty(false);
    setReview(true);
  }

  async function handleRecognize() {
    if (recognizeLockRef.current || busyMode !== null) {
      return;
    }
    if (!token) {
      setErrorText('当前未登录，无法调用识别接口。');
      return;
    }
    if (pickedImage && !pickedImage.base64) {
      setErrorText('原图已失效，请重新选择图片。');
      return;
    }
    if (!pickedImage?.base64 && !hintText.trim()) {
      setErrorText('请先拍照、选择图片，或写下吃了什么。');
      return;
    }
    recognizeLockRef.current = true;
    setBusyMode('recognize');
    setErrorText('');
    Keyboard.dismiss();
    setSaved(false);
    try {
      const result = await recognizeFoods(token, {
        image_base64: pickedImage?.base64 || undefined,
        mode: recognition && pickedImage ? 'retry' : 'initial',
        hint_text: hintText.trim() || undefined,
      });
      setReview(true);
      if (recognition && !result.items.length) {
        setErrorText('未识别到新的食物，已保留上次结果，可手动修改。');
        return;
      }
      // 视觉模型可能拆分整道菜，保留两套结果供选择，避免合并后重复计量。
      if (hasEdits) {
        setPendingResult(result);
        return;
      }
      applyResult(result);
    } catch (error) {
      if (recognition) setReview(true);
      setErrorText(error instanceof Error ? error.message : '识别失败，请稍后重试。');
    } finally {
      recognizeLockRef.current = false;
      setBusyMode(null);
    }
  }

  function handleSelectFood(food: FoodCatalogItem) {
    if (picker?.type !== 'food') return;
    const foodPickerTarget = picker.target;
    if (foodPickerTarget === 'new') {
      markAsEdited((prev) => [...prev, createEditableRecognitionItem(food)]);
    } else if (foodPickerTarget) {
      markAsEdited((prev) =>
        prev.map((item) =>
          item.local_id === foodPickerTarget
            ? createEditableRecognitionItem(food, {
                local_id: item.local_id,
                confidence: item.confidence,
                source: 'manual',
                weight_g: item.weight_g || food.defaultWeightG,
                notes: item.notes,
              })
            : item,
        ),
      );
    }

    setPicker(null);
  }

  async function handleRefreshAnalysis() {
    if (busyMode !== null || !editableItems.length) {
      return;
    }
    setBusyMode('analysis');
    setErrorText('');
    try {
      await refreshNutritionAnalysis(editableItems);
    } catch (error) {
      console.error('[AI] refresh analysis failed', error);
      setErrorText(error instanceof Error ? error.message : '更新营养分析失败。');
    } finally {
      setBusyMode(null);
    }
  }

  async function handleSaveMeal() {
    if (!mealType || busy) return;
    if (!token) {
      setErrorText('当前未登录，无法保存餐次。');
      return;
    }
    if (!editableItems.length) {
      setErrorText('当前没有可保存的识别食物项。');
      return;
    }
    setBusyMode('save');
    setErrorText('');
    try {
      await createMeal(
        {
          meal_type: mealType,
          eaten_at: new Date().toISOString(),
          client_request_id: `ai-${Date.now().toString(36)}`,
          note: recognition?.scene_summary ? `智能识别 ${recognition.scene_summary}` : '智能识别导入',
          items: editableItems.map((item) => ({
            food_name: item.display_name || item.food_name || item.name,
            food_category: item.food_category,
            weight_g: item.weight_g,
            source: item.source || 'ai',
            nutrition: item.nutrition || {},
          })),
        },
        token,
      );
      setPickedImage(null);
      setHintText('');
      resetRecognitionState();
      setSaved(true);
    } catch (error) {
      console.error('[AI] save meal failed', error);
      setErrorText(error instanceof Error ? error.message : '保存识别结果失败。');
    } finally {
      setBusyMode(null);
    }
  }

  const insets = useSafeAreaInsets();
  const available = height - insets.top - insets.bottom;
  const compact = available < 766;
  const artWidth = Math.min(width - 75, available * (compact ? 0.305 : 0.36), 340);
  const startAdding = () => setPicker({ type: 'food', target: 'new', category: 'protein' });
  const closePicker = () => setPicker(null);
  const feedback = errorText ? (
    <Text accessibilityRole="alert" style={s.error}>
      {errorText}
    </Text>
  ) : null;

  if (!review || !recognition) {
    return (
      <Page key="input" tab>
        <JournalHeader title="记录这一餐" />
        {saved && (
          <Reveal style={[s.row, { marginBottom: 16 }]}>
            <CheckCircle size={20} color={c.green} />
            <Text accessibilityLiveRegion="polite" style={[s.heading, { color: c.green }]}>
              这一餐已保存
            </Text>
          </Reveal>
        )}
        <View style={[styles.preview, { height: artWidth * 0.76 }]}>
          {pickedImage ? (
            <Reveal style={StyleSheet.absoluteFill}>
              <ExpoImage source={{ uri: pickedImage.uri }} style={styles.photo} contentFit="contain" />
              <View style={styles.remove}>
                <RoundKey
                  label="移除图片"
                  disabled={busy}
                  onPress={() => {
                    setPickedImage(null);
                    resetRecognitionState();
                  }}
                >
                  <X size={16} color={c.ink} />
                </RoundKey>
              </View>
            </Reveal>
          ) : (
            <Tap accessibilityLabel="拍摄餐盘" disabled={busy} onPress={pickFromCamera}>
              <Sketch name="camera" width={artWidth} />
            </Tap>
          )}
          <View pointerEvents="none" style={StyleSheet.absoluteFill}>
            <Svg width="100%" height="100%" viewBox="0 0 362 236" preserveAspectRatio="none">
              <Path
                d="M1 28V13Q1 1 13 1H28M334 1H349Q361 1 361 13V28M1 208V223Q1 235 13 235H28M334 235H349Q361 235 361 223V208"
                stroke={c.ink}
                fill="none"
                strokeWidth={1.7}
              />
            </Svg>
          </View>
        </View>
        <View style={[styles.choices, compact && { marginVertical: 14 }]}>
          <Tap style={styles.choice} disabled={busy} onPress={pickFromCamera}>
            <View style={s.key}>
              <Camera size={19} color={c.ink} />
            </View>
            <Text style={s.heading}>{busyMode === 'camera' ? '打开中…' : '拍照识别'}</Text>
          </Tap>
          <Tap style={styles.choice} disabled={busy} onPress={pickFromLibrary}>
            <View style={s.key}>
              <ImageIcon size={19} color={c.ink} />
            </View>
            <Text style={s.heading}>{busyMode === 'library' ? '读取中…' : '从相册选择'}</Text>
          </Tap>
        </View>
        <View style={s.between}>
          <Text style={s.heading}>吃了什么？</Text>
          <Text style={s.meta}>也可以只写文字</Text>
        </View>
        <JournalInput
          multiline
          editable={!busy}
          accessibilityLabel="吃了什么"
          style={[s.input, s.rule]}
          placeholder="比如，半碗米饭、番茄炒蛋和一份青菜"
          placeholderTextColor={c.secondary}
          value={hintText}
          onChangeText={(text) => {
            setHintText(text);
            setSaved(false);
            setErrorText('');
          }}
        />
        <View style={[styles.foot, compact && { paddingTop: 14, gap: 12 }]}>
          {!compact && !recognition && !saved && !errorText && (
            <Note title="食伴小贴士">
              <Text style={s.body}>拍照时，把整个餐盘放进画面。调料和分量可以写在上面。</Text>
            </Note>
          )}
          {!!pickedImage && (
            <Text style={s.meta}>补充文字、初识不确定或重新识别时，照片将发送至视觉模型复核。</Text>
          )}
          {feedback}
          {recognition && (
            <LinkAction
              label="返回上次识别结果"
              disabled={busy}
              onPress={() => {
                setErrorText('');
                setReview(true);
              }}
            />
          )}
          <Primary
            label={busyMode === 'recognize' ? '正在识别食物…' : recognition ? '重新识别' : '开始识别'}
            onPress={handleRecognize}
            disabled={busy}
            busy={busyMode === 'recognize'}
          />
        </View>
      </Page>
    );
  }

  const stageAspectRatio = resolveImageAspectRatio(recognition, pickedImage);
  const boxes = editableItems.flatMap((item) =>
    isValidBbox(item.bbox) ? [{ item, bbox: item.bbox }] : [],
  );
  const handleStageLayout = (event: LayoutChangeEvent) => {
    const { width: stageWidth, height: stageHeight } = event.nativeEvent.layout;
    setStageSize((prev) =>
      prev && prev.width === stageWidth && prev.height === stageHeight
        ? prev
        : { width: stageWidth, height: stageHeight },
    );
  };

  return (
    <Page key="review" tab>
      <JournalHeader
        title="识别结果"
        context={providerLabel}
        action={
          <RoundKey label="返回输入" disabled={busy} onPress={openInput}>
            <CaretLeft size={18} color={c.ink} />
          </RoundKey>
        }
      />
      <Reveal style={{ gap: 14 }}>
        {!!pickedImage && (
          <View
            style={[styles.stage, { aspectRatio: stageAspectRatio, backgroundColor: c.sticker }]}
            onLayout={handleStageLayout}
          >
            <ExpoImage source={{ uri: pickedImage.uri }} style={styles.stagePhoto} contentFit="contain" />
            {!!stageSize &&
              boxes.map(({ item, bbox }) => {
                const [x1, y1, x2, y2] = bbox;
                const left = x1 * stageSize.width;
                const top = y1 * stageSize.height;
                const width = (x2 - x1) * stageSize.width;
                const height = (y2 - y1) * stageSize.height;
                if (width <= 0 || height <= 0) return null;
                const name = item.display_name || item.food_name || item.name;
                const label =
                  item.confidence != null ? `${name} ${Math.round(item.confidence * 100)}%` : name;
                const labelMaxWidth = Math.max(64, Math.min(180, stageSize.width - 8));
                const labelLeft = Math.min(Math.max(0, left), Math.max(0, stageSize.width - labelMaxWidth));
                // 检测框靠近顶部时把标签放进框内，避免超出图片区域。
                const labelTop = top >= 24 ? top - 22 : Math.min(top, Math.max(0, stageSize.height - 20));
                return (
                  <React.Fragment key={item.local_id}>
                    <View
                      pointerEvents="none"
                      style={[
                        styles.bbox,
                        { left, top, width, height, borderColor: c.ink },
                      ]}
                    />
                    <View
                      pointerEvents="none"
                      style={[
                        styles.bboxLabel,
                        {
                          left: labelLeft,
                          top: labelTop,
                          maxWidth: labelMaxWidth,
                          backgroundColor: c.ink,
                        },
                      ]}
                    >
                      <Text numberOfLines={1} style={[styles.bboxLabelText, { color: c.sticker }]}>
                        {label}
                      </Text>
                    </View>
                  </React.Fragment>
                );
              })}
          </View>
        )}
        {!!pickedImage && (
          <View style={s.between}>
            <LinkAction label="补充说明" onPress={openInput} disabled={busy} />
            <LinkAction label={busyMode === 'recognize' ? '正在复核…' : '重新识别'} onPress={handleRecognize} disabled={busy} />
          </View>
        )}
        {recognition.recognition_path === 'review_failed' && !errorText && (
          <Text accessibilityRole="alert" style={s.body}>{recognition.message}</Text>
        )}
        {feedback}
        <View style={s.between}>
          <Text style={s.section}>核对食物</Text>
          <Tap disabled={busy} style={[s.row, { gap: 4 }]} hitSlop={10} onPress={startAdding}>
            <Plus size={17} color={c.ink} />
            <Text style={s.heading}>新增</Text>
          </Tap>
        </View>
        {!editableItems.length && (
          <Note title="还没有食物">
            <Text style={s.body}>点右上方的「新增」手动补一项，或返回重新识别。</Text>
          </Note>
        )}
        {editableItems.map((item) => {
          const food = resolveFoodByCanonicalName(item.canonical_name);
          const name = item.display_name || item.food_name || item.name;
          const calories = Math.round(scaleNutrition(item.nutrition, item.weight_g).calories);
          return (
            <View key={item.local_id} style={[s.rule, { paddingBottom: 12 }]}>
              <View style={[s.row, { gap: 8 }]}>
                <Tap
                  disabled={busy}
                  style={s.fill}
                  accessibilityLabel={`更换${name}`}
                  onPress={() =>
                    setPicker({ type: 'food', target: item.local_id, category: food?.category || 'protein' })
                  }
                >
                  <Text style={s.heading}>{name}</Text>
                  <Text style={s.meta}>{width < 360 ? '更换' : '更换食物'} · {calories} 千卡</Text>
                </Tap>
                <Tap
                  disabled={busy}
                  style={[s.row, { gap: 4, minHeight: 44 }]}
                  accessibilityLabel={`调整${name}重量`}
                  onPress={() => setPicker({ type: 'weight', item })}
                >
                  <Text style={s.heading}>{item.weight_g || 0} 克</Text>
                  <CaretDown size={15} color={c.ink} />
                </Tap>
                <Tap
                  accessibilityLabel={`删除${name}`}
                  disabled={busy}
                  style={styles.delete}
                  onPress={() =>
                    markAsEdited((prev) => prev.filter((entry) => entry.local_id !== item.local_id))
                  }
                >
                  <Trash size={22} color={c.danger} />
                </Tap>
              </View>
              {(food || item.food_category || item.confidence != null) && (
                <Text style={s.meta}>
                  {(food ? FOOD_CATEGORY_LABELS[food.category] : item.food_category) || '未分类'}
                  {item.confidence != null ? ` · 置信度 ${Math.round(item.confidence * 100)}%` : ''}
                </Text>
              )}
            </View>
          );
        })}
        {recognitionTotals && (
          <>
            <View style={s.between}>
              <Text style={s.section}>餐次估算</Text>
              <Text style={s.heading}>{Math.round(recognitionTotals.calories)} 千卡</Text>
            </View>
            <Figures
              items={[
                [formatNutritionValue(recognitionTotals.protein), '蛋白质 · 克'],
                [formatNutritionValue(recognitionTotals.fat), '脂肪 · 克'],
                [formatNutritionValue(recognitionTotals.carbs), '碳水 · 克'],
              ]}
            />
            <View style={s.between}>
              <Text style={s.section}>营养分析</Text>
              {busyMode === 'analysis' ? (
                <View style={s.row}>
                  <ActivityIndicator color={c.ink} />
                  <Text style={s.body}>分析中…</Text>
                </View>
              ) : (
                <LinkAction label={analysis ? '更新分析' : '查看详细分析'} onPress={handleRefreshAnalysis} disabled={busy} />
              )}
            </View>
            {analysis && analysisDirty && busyMode !== 'analysis' && !errorText && (
              <Text style={s.body}>食物或重量已修改，请更新分析后再查看建议。</Text>
            )}
            {insight && !analysisDirty && (
              <Reveal>
                <Note title="食伴小记">
                  <Text style={s.text}>{insight.summary}</Text>
                </Note>
                <View style={{ gap: 6, marginTop: 20 }}>
                  {insight.strengths.map((item, i) => (
                    <Text key={i} style={s.body}>
                      <Text style={{ color: c.green, fontWeight: '700' }}>优点　</Text>
                      {item}
                    </Text>
                  ))}
                  {insight.risks.map((item, i) => (
                    <Text key={i} style={s.body}>
                      <Text style={{ color: c.warning, fontWeight: '700' }}>留意　</Text>
                      {item}
                    </Text>
                  ))}
                  {insight.next_actions.map((item, i) => (
                    <Text key={i} style={s.body}>
                      <Text style={{ color: c.info, fontWeight: '700' }}>建议　</Text>
                      {item}
                    </Text>
                  ))}
                </View>
              </Reveal>
            )}
          </>
        )}
        {!!editableItems.length && (
          <MealTypePicker value={mealType} onSelect={setMealType} disabled={busy} />
        )}
        <Primary
          label={busyMode === 'save' ? '正在保存…' : mealType ? '保存为' + mealLabels[mealType] : '请选择餐次'}
          onPress={handleSaveMeal}
          busy={busyMode === 'save'}
          disabled={busy || !mealType || !editableItems.length}
        />
      </Reveal>
      {pendingResult && (
        <MealSheet title="使用新的识别结果？" close={() => setPendingResult(null)}>
          <Text style={s.body}>
            {pendingResult.items.map((item) => (item.display_name || item.name) + ' ' + item.weight_g + ' 克').join('、')}
          </Text>
          <Text style={s.meta}>使用新结果会替换已手动修改的食物和份量。</Text>
          <Primary label="使用新结果" onPress={() => applyResult(pendingResult)} />
          <LinkAction label="保留我的修改" onPress={() => setPendingResult(null)} />
        </MealSheet>
      )}
      {picker?.type === 'food' && (
        <FoodPicker
          adding={picker.target === 'new'}
          category={picker.category}
          close={closePicker}
          onSelect={handleSelectFood}
        />
      )}
      {picker?.type === 'weight' && (
        <WeightPicker
          close={closePicker}
          name={picker.item.display_name || picker.item.name}
          weight={picker.item.weight_g || 0}
          onSelect={(weight) => {
            markAsEdited((prev) =>
              prev.map((item) =>
                item.local_id === picker.item.local_id ? { ...item, weight_g: weight } : item,
              ),
            );
            closePicker();
          }}
        />
      )}
    </Page>
  );
}

const styles = StyleSheet.create({
  preview: { alignItems: 'center', justifyContent: 'center', marginTop: 4 },
  photo: { width: '100%', height: '100%', borderRadius: 16 },
  stage: { width: '100%', borderRadius: 16, overflow: 'hidden' },
  stagePhoto: { width: '100%', height: '100%' },
  bbox: { position: 'absolute', borderWidth: 2, borderRadius: 4 },
  bboxLabel: {
    position: 'absolute',
    zIndex: 1,
    paddingHorizontal: 5,
    paddingVertical: 2,
    borderRadius: 4,
  },
  bboxLabelText: { fontSize: 11, lineHeight: 15, fontWeight: '600' },
  remove: { position: 'absolute', top: 8, right: 8 },
  choices: { flexDirection: 'row', gap: 54, justifyContent: 'center', marginTop: 18, marginBottom: 28 },
  choice: { gap: 7, alignItems: 'center' },
  foot: { flexGrow: 1, justifyContent: 'space-evenly', paddingTop: 24, gap: 22 },
  delete: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
});
