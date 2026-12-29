import { butterHatch } from './tokens';

const lightColors = { ...butterHatch.colors, error: '#983D2E', danger: '#D32F2F', warning: '#C58A00', info: '#2F6FA3' };
export type Palette = { [K in keyof typeof lightColors]: string };

// 深色模式保留图版和套印色，只反转纸面与墨色的明暗关系。
const darkColors: Palette = {
  ...lightColors,
  paper: '#24221D',
  sheet: '#302E27',
  mealPaper: '#3B3529',
  sticker: '#3A372F',
  ink: '#F7F5EC',
  warmInk: '#F0EAD8',
  secondary: '#CFC7B2',
  faint: '#ABA38C',
  hairline: '#615C4E',
  green: '#78D1BA',
  error: '#FFB6A4',
  danger: '#FF6B6B',
  warning: '#FFD166',
  info: '#8CC8FF',
};

export function getPalette(scheme: 'light' | 'dark' | null | undefined): Palette {
  return scheme === 'dark' ? darkColors : lightColors;
}
