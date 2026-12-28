import { TextInput, type TextInputProps } from 'react-native';
import { usePalette } from '@/hooks/use-palette';

export function JournalInput(props: TextInputProps) {
  const c = usePalette();
  return (
    <TextInput {...props} underlineColorAndroid="transparent" cursorColor={c.ink} selectionColor={c.ink} />
  );
}
