import React, { useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';
import { useRouter } from 'expo-router';
import { JournalInput } from '@/components/journal-input';
import { LinkAction, Page, Primary, Reveal } from '@/components/journal';
import { Sketch } from '@/components/journal-art';
import { useJournal } from '@/hooks/use-journal';
import { setAuthToken } from '@/hooks/use-auth-token';
import { getApiBaseUrl } from '@/services/api';
import { setRefreshToken, setUserProfileRaw } from '@/storage/auth-storage';

export default function LoginScreen() {
  const router = useRouter();
  const { c, s } = useJournal();
  const { height, width } = useWindowDimensions();
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const apiBaseUrl = getApiBaseUrl();

  const handleLogin = async () => {
    if (!phone.trim() || !password) {
      setError('请输入手机号和密码');
      return;
    }

    setError('');
    setIsSubmitting(true);

    try {
      const resp = await fetch(`${apiBaseUrl}/auth/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ phone: phone.trim(), password }),
      });

      const data = await resp.json().catch(() => null);

      if (!resp.ok) {
        setError(data?.error || '登录失败，请检查手机号或密码');
        return;
      }

      await setRefreshToken(data?.refresh_token || null);
      await setUserProfileRaw(JSON.stringify(data?.user || {}));
      await setAuthToken(data?.access_token || null);

      router.replace('/(tabs)');
    } catch (err) {
      console.error('[Login] 登录异常:', err);
      setError('网络异常，请稍后重试');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Page contentStyle={{ justifyContent: 'center', paddingHorizontal: 26, gap: 20 }}>
      <View style={{ gap: 6 }}>
        <Text style={s.meta}>饮食记录　·　营养分析</Text>
        <Text style={[s.title, { fontSize: 40 }]}>拧心食伴</Text>
      </View>
      <Reveal style={{ alignSelf: 'center' }}>
        <Sketch name="meal" width={Math.min(width - 60, height * 0.39, 360)} />
      </Reveal>
      <View>
        <Text style={s.heading}>手机号</Text>
        <JournalInput
          value={phone}
          onChangeText={setPhone}
          keyboardType="phone-pad"
          autoComplete="tel"
          placeholder="请输入手机号"
          placeholderTextColor={c.secondary}
          style={[s.input, s.rule]}
        />
      </View>

      <View>
        <Text style={s.heading}>密码</Text>
        <JournalInput
          value={password}
          onChangeText={setPassword}
          placeholder="请输入密码"
          placeholderTextColor={c.secondary}
          secureTextEntry
          autoCapitalize="none"
          autoComplete="current-password"
          style={[s.input, s.rule]}
          onSubmitEditing={() => {
            if (!isSubmitting) void handleLogin();
          }}
        />
      </View>
      {!!error && (
        <Text accessibilityRole="alert" style={s.error}>
          {error}
        </Text>
      )}
      <View style={{ gap: 10 }}>
        <Primary label={isSubmitting ? '登录中…' : '登录'} onPress={handleLogin} busy={isSubmitting} />
        <LinkAction
          label="没有账号？去注册"
          disabled={isSubmitting}
          onPress={() => router.push('/register')}
        />
      </View>
    </Page>
  );
}
