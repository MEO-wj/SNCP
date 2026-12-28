import { Image } from 'expo-image';
import { useState } from 'react';
import { View } from 'react-native';

import { Sketch } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { usePalette } from '@/hooks/use-palette';

export function Avatar({ uri, size }: { uri?: string | null; size: number }) {
  const c = usePalette();
  const [failed, setFailed] = useState<string>();
  const url = uri?.trim();
  return (
    <View
      style={{
        width: size,
        height: size,
        backgroundColor: t.colors.butter,
        overflow: 'hidden',
        borderRadius: size / 2,
        borderWidth: 1,
        borderColor: c.ink,
      }}
    >
      <Sketch name="portrait" width={size - 2} paper={t.colors.butter} />
      {url && url !== failed && (
        <Image
          key={url}
          source={{ uri: url }}
          contentFit="cover"
          onError={() => setFailed(url)}
          style={{ position: 'absolute', width: '100%', height: '100%' }}
        />
      )}
    </View>
  );
}
