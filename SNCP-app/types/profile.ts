export type HealthProfile = {
  gender?: string | null;
  birth_year?: number | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  chronic_conditions?: string[];
  allergies?: string[];
  taste_preferences?: string[];
};
