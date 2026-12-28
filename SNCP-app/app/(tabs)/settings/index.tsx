import React, { useCallback, useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Constants from 'expo-constants';
import { Image } from 'expo-image';
import { useFocusEffect, useRouter } from 'expo-router';
import { Bell, CaretRight, Desktop, Moon, PencilSimpleLine, SunDim, TagSimple } from 'phosphor-react-native';

import { Figures, JournalHeader, LinkAction, Page, Reveal, Tap } from '@/components/journal';
import { Sketch, Squiggle } from '@/components/journal-art';
import { butterHatch as t } from '@/constants/tokens';
import { useJournal } from '@/hooks/use-journal';
import { setAuthToken, useAuthToken } from '@/hooks/use-auth-token';
import { useUserProfile } from '@/hooks/use-user-profile';
import { clearAuthStorage, getUserProfileRaw } from '@/storage/auth-storage';
import {
  getThemePreference,
  setThemePreference as saveThemePreference,
  type ThemePreference,
} from '@/storage/theme-storage';
import { fetchMyAccount } from '@/services/account';
import { reportLogoutActivityIfNeeded } from '@/services/activity';
import { fetchProfile } from '@/services/profile';
import type { HealthProfile } from '@/types/profile';

const NO_CHRONIC_DISEASE_LABEL = '无慢性病';

export default function SettingsScreen() {
  const router = useRouter();
  const { c, s } = useJournal();
  const token = useAuthToken();
  const userProfile = useUserProfile();
  const appVersion = String(Constants.expoConfig?.version || '未知版本');
  const [cachedUserProfile, setCachedUserProfile] = useState<{
    id?: string;
    display_name?: string;
    phone?: string;
    roles?: string[];
    avatar_url?: string | null;
  } | null>(null);
  const activeUserProfile = cachedUserProfile || userProfile;
  const roleSet = new Set(activeUserProfile?.roles || []);

  const [profile, setProfile] = useState<HealthProfile>({});
  const [themePreference, setThemePreference] = useState<ThemePreference>('system');

  const loadProfile = useCallback(() => {
    if (!token) {
      return;
    }
    fetchProfile(token)
      .then((res) => setProfile(res.profile || {}))
      .catch(() => {});
  }, [token]);

  const loadCachedUserProfile = useCallback(() => {
    void getUserProfileRaw().then((value) => {
      try {
        const parsed = value
          ? (JSON.parse(value) as {
              id?: string;
              display_name?: string;
              phone?: string;
              roles?: string[];
              avatar_url?: string | null;
            })
          : null;
        setCachedUserProfile(parsed);
      } catch {
        setCachedUserProfile(null);
      }
    });
  }, []);

  const loadAccountProfile = useCallback(() => {
    if (!token) {
      return;
    }
    fetchMyAccount(token)
      .then((account) => {
        setCachedUserProfile({
          id: account.user_id,
          display_name: account.display_name,
          phone: account.phone,
          roles: account.roles || [],
          avatar_url: account.avatar_url || null,
        });
      })
      .catch(() => {});
  }, [token]);

  useFocusEffect(
    useCallback(() => {
      loadProfile();
      loadCachedUserProfile();
      loadAccountProfile();
    }, [loadAccountProfile, loadCachedUserProfile, loadProfile]),
  );

  useEffect(() => {
    let mounted = true;
    void getThemePreference().then((nextPreference) => {
      if (mounted) {
        setThemePreference(nextPreference);
      }
    });
    return () => {
      mounted = false;
    };
  }, []);

  const handleThemeChange = (preference: ThemePreference) => {
    setThemePreference(preference);
    void saveThemePreference(preference);
  };

  const themeOptions = [
    { value: 'system', label: '跟随系统', Icon: Desktop },
    { value: 'light', label: '日间', Icon: SunDim },
    { value: 'dark', label: '夜间', Icon: Moon },
  ] as const;
  const conditions = profile.chronic_conditions?.filter(Boolean) ?? [];
  const noCondition = conditions.includes(NO_CHRONIC_DISEASE_LABEL);
  const summary = [
    profile.gender,
    profile.birth_year && `${profile.birth_year} 年生`,
    ...conditions.filter((item) => item !== NO_CHRONIC_DISEASE_LABEL),
  ]
    .filter(Boolean)
    .join(' · ');
  const role = roleSet.has('webmaster') ? '站长' : roleSet.has('admin') ? '管理员' : '成员';
  const displayName = activeUserProfile?.display_name || '未设置昵称';
  const avatar = activeUserProfile?.avatar_url;
  const phone = activeUserProfile?.phone?.replace(/^(\d{3})\d{4}(\d{4})$/, '$1****$2');
  const handleLogout = async () => {
    await reportLogoutActivityIfNeeded(token);
    await clearAuthStorage();
    await setAuthToken(null);
    router.replace('/login');
  };

  return (
    <Page tab>
      <JournalHeader title="我的" />
      <Tap
        accessibilityLabel="编辑个人信息"
        onPress={() => router.push('/settings/account')}
        style={[s.row, s.sticker]}
      >
        {avatar ? (
          <Image source={{ uri: avatar }} style={styles.avatar} />
        ) : (
          <View style={styles.avatar}>
            <Text style={styles.initial}>{activeUserProfile?.display_name?.slice(0, 1) || '我'}</Text>
          </View>
        )}
        <View style={[s.fill, { gap: 6 }]}>
          <View style={s.row}>
            <Text numberOfLines={1} style={[s.title, { flexShrink: 1 }]}>
              {displayName}
            </Text>
            <Text style={s.meta}>{role}</Text>
          </View>
          <Text style={s.meta}>{phone ? `已绑定　${phone}` : '未绑定手机号'}</Text>
        </View>
        <View style={styles.edit}>
          <View style={s.key}>
            <PencilSimpleLine size={18} color={c.ink} />
          </View>
          <Text style={s.meta}>账号信息</Text>
        </View>
      </Tap>
      <Tap style={styles.section} onPress={() => router.push('/settings/profile')}>
        <View style={s.between}>
          <Text style={s.section}>健康档案</Text>
          <View style={s.row}>
            <Text style={s.meta}>查看与编辑</Text>
            <CaretRight size={16} color={c.ink} />
          </View>
        </View>
        <Figures
          items={[
            [String(profile.height_cm || '待填'), '身高 · 厘米'],
            [String(profile.weight_kg || '待填'), '体重 · 千克'],
            [noCondition ? '无' : conditions.length ? `${conditions.length} 项` : '待填', '慢病'],
          ]}
        />
        {!!summary && <Text style={s.meta}>{summary}</Text>}
      </Tap>
      <View style={styles.section}>
        <Text style={s.section}>日夜间模式</Text>
        <View style={[s.between, s.rule, { paddingBottom: 12, flexWrap: 'wrap' }]}>
          {themeOptions.map(({ value, label, Icon }) => {
            const active = value === themePreference;
            const color = active ? c.ink : c.secondary;
            return (
              <Tap
                key={value}
                accessibilityState={{ selected: active }}
                onPress={() => handleThemeChange(value)}
                style={[s.row, { minHeight: 44, gap: 5, paddingHorizontal: 3 }]}
              >
                <Icon size={19} color={color} />
                <Text style={{ fontSize: 15, fontWeight: active ? '600' : '400', color }}>{label}</Text>
                {active && (
                  <Reveal style={styles.underline}>
                    <Squiggle color={color} width={label.length * 15} />
                  </Reveal>
                )}
              </Tap>
            );
          })}
        </View>
      </View>
      <Tap style={[s.row, s.rule, styles.line]} onPress={() => router.push('/reminders')}>
        <Bell size={20} color={c.ink} />
        <Text style={[s.fill, s.heading]}>提醒设置</Text>
        <CaretRight size={16} color={c.ink} />
      </Tap>
      <View style={[s.row, s.rule, styles.line]}>
        <TagSimple size={20} color={c.ink} />
        <Text style={[s.fill, s.heading]}>当前版本</Text>
        <Text style={s.heading}>{appVersion}</Text>
      </View>
      <View style={[s.row, { marginVertical: 16 }]}>
        <Sketch name="doctor" width={78} />
        <View style={[s.fill, { gap: 6 }]}>
          <Text style={s.heading}>下顿饭见！</Text>
          <Text style={s.body}>想按时记餐，可以设个提醒。</Text>
        </View>
      </View>
      <LinkAction label="退出登录" onPress={handleLogout} />
    </Page>
  );
}

const styles = StyleSheet.create({
  avatar: {
    width: 58,
    height: 58,
    backgroundColor: t.colors.butter,
    borderRadius: 29,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1.5,
    borderColor: t.colors.ink,
  },
  initial: { fontSize: 24, fontWeight: '600', color: t.colors.ink },
  edit: { alignItems: 'center', gap: 4 },
  section: { marginTop: t.spacing.section, gap: 12 },
  underline: { position: 'absolute', bottom: 2, right: 3 },
  line: { minHeight: 56 },
});
