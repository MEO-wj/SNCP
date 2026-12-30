export type HealthProfile = {
  nutrition_targets?: Record<string, number>;
  nutrition_limits?: Record<string, number>;
  gender?: string | null;
  birth_year?: number | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  chronic_conditions?: string[];
  allergies?: string[];
  blocked_foods?: string[];
  taste_preferences?: string[];
};
