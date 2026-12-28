import { useMemo } from 'react';
import { Platform, StyleSheet } from 'react-native';

import type { Palette } from '@/constants/palette';
import { butterHatch as t } from '@/constants/tokens';
import { usePalette } from '@/hooks/use-palette';

export const numberFont = Platform.select({ android: 'serif', default: t.font.number });

function styles(c: Palette) {
  const { size, spacing, font, radius } = t;
  const title = { color: c.ink, fontWeight: '600' as const };
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.paper },
    page: {
      flexGrow: 1,
      width: '100%',
      maxWidth: 560,
      alignSelf: 'center',
      paddingHorizontal: spacing.page,
      paddingTop: 12,
      paddingBottom: 26,
    },
    row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
    between: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
    fill: { flex: 1 },
    title: { ...title, fontSize: size.screen },
    section: { ...title, fontSize: size.section },
    heading: { ...title, fontSize: size.row },
    text: { color: c.ink, fontSize: size.body, lineHeight: 22 },
    body: { color: c.secondary, fontSize: size.body, lineHeight: 22 },
    meta: { color: c.secondary, fontSize: 12, lineHeight: 18, letterSpacing: font.labelSpacing },
    error: { color: c.error, fontSize: 14, lineHeight: 21 },
    rule: { borderBottomWidth: t.line.hairline, borderBottomColor: c.hairline },
    input: { color: c.ink, fontSize: 16, paddingVertical: 12, paddingHorizontal: 0, minHeight: 48 },
    key: {
      width: t.control.roundKey,
      height: t.control.roundKey,
      borderRadius: radius.pill,
      borderColor: c.ink,
      borderWidth: 1.4,
      backgroundColor: c.sticker,
      alignItems: 'center',
      justifyContent: 'center',
    },
    sticker: {
      backgroundColor: c.sticker,
      borderRadius: radius.hero,
      padding: 16,
      borderColor: '#22232212',
      borderWidth: 0.7,
      boxShadow: [t.shadow.sticker, t.shadow.contact].map(({ y, blur, opacity }) => ({
        offsetX: 0,
        offsetY: y,
        blurRadius: blur,
        color: `rgba(56,51,44,${opacity})`,
      })),
    },
    note: {
      borderRadius: radius.note,
      marginHorizontal: 4,
      transform: [{ rotate: `${t.rotation.note}deg` }],
    },
  });
}

export function useJournal() {
  const c = usePalette();
  const s = useMemo(() => styles(c), [c]);
  return { c, s };
}
