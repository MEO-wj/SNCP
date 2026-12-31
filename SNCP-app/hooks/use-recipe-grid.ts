import { useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { butterHatch as t } from '@/constants/tokens';

export function useRecipeGrid(columns?: number) {
  const { width, height, fontScale } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const cols = columns ?? (width < 360 || fontScale > 1.2 ? 2 : 3);
  const gap = t.spacing.column;
  const tileWidth = Math.floor(
    (Math.min(width - insets.left - insets.right, 560) - 2 * t.spacing.page - (cols - 1) * gap) / cols,
  );
  return { height, fontScale, insets, cols, gap, tileWidth };
}
