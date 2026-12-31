import type { RecipeFeatures } from '../types';
import { Field } from './ui';

const lists = {
  aliases: '别名', cooking_methods: '做法', flavors: '口味', textures: '口感',
  meal_types: '适用餐次', allergens: '过敏原',
} as const;
const nutrients = {
  calories: '能量 kcal', protein: '蛋白质 g', fat: '脂肪 g', carbs: '碳水化合物 g',
  fiber: '膳食纤维 g', sodium: '钠 mg', sugar: '糖 g',
};

export default function RecipeFeaturesEditor({ value, onChange, requireSummary }: {
  requireSummary?: boolean;
  value: RecipeFeatures;
  onChange: (changes: Partial<RecipeFeatures>) => void;
}) {
  return (
    <>
      <Field label="简介" optional={!requireSummary} hint="简述可以补充的营养，不写精确数值或疗效。">
        <textarea value={value.summary ?? ''} onChange={(e) => onChange({ summary: e.target.value })} />
      </Field>
      <div className="grid-2">
        <Field label="类别" optional>
          <input value={value.food_category ?? ''} onChange={(e) => onChange({ food_category: e.target.value })} />
        </Field>
        {(Object.keys(lists) as (keyof typeof lists)[]).map((key) => (
          <Field key={key} label={lists[key]} optional>
            <input placeholder="用逗号分隔" value={value[key]?.join('，') ?? ''}
              onChange={(e) => onChange({
                [key]: e.target.value.split(/[,，]/),
                ...(key === 'allergens' ? { allergens_verified: false } : {}),
              })} />
          </Field>
        ))}
      </div>
      <label>
        <input type="checkbox" checked={value.allergens_verified ?? false}
          onChange={(e) => onChange({ allergens_verified: e.target.checked })} />
        已核对全部食材及过敏原
      </label>
      <div className="grid-2">
        <Field label="营养计量依据" hint="依据未知时不用于营养评分。">
          <select value={value.nutrition_basis ?? 'unknown'}
            onChange={(e) => onChange({ nutrition_basis: e.target.value as RecipeFeatures['nutrition_basis'] })}>
            <option value="unknown">未知</option>
            <option value="per_100g">每 100 克</option>
            <option value="per_recipe">整道菜</option>
            <option value="per_serving">每份</option>
          </select>
        </Field>
        <Field label="营养数据来源" optional>
          <input value={value.nutrition_source ?? ''} onChange={(e) => onChange({ nutrition_source: e.target.value })} />
        </Field>
        {(['servings', 'serving_g'] as const).map((key) => (
          <Field key={key} label={key === 'servings' ? '整道菜份数' : '每份克重'} optional>
            <input type="number" step="any" min="0.01" value={value[key] ?? ''}
              onChange={(e) => onChange({ [key]: e.target.value ? Number(e.target.value) : null })} />
          </Field>
        ))}
        {Object.entries(nutrients).map(([key, label]) => (
          <Field label={label} key={key} optional>
            <input type="number" min="0" step="any" placeholder="未知请留空" value={value.nutrition?.[key] ?? ''}
              onChange={(e) => {
                const nutrition = { ...value.nutrition };
                if (e.target.value) nutrition[key] = Number(e.target.value);
                else delete nutrition[key];
                onChange({ nutrition });
              }} />
          </Field>
        ))}
      </div>
    </>
  );
}
