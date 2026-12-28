import { useCallback, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { getUserProfileRaw } from '@/storage/auth-storage';

type UserProfile = {
  id?: string;
  display_name?: string;
  phone?: string;
  roles?: string[];
  avatar_url?: string | null;
};

export function useUserProfile() {
  const [profile, setProfile] = useState<UserProfile | null>(null);

  useFocusEffect(
    useCallback(() => {
      let mounted = true;
      getUserProfileRaw().then((value) => {
        if (!mounted) {
          return;
        }
        try {
          const parsed = value ? (JSON.parse(value) as UserProfile) : null;
          setProfile(parsed);
        } catch {
          setProfile(null);
        }
      });
      return () => {
        mounted = false;
      };
    }, []),
  );

  return profile;
}
