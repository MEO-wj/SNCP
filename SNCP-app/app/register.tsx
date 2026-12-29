import React, { useState } from 'react';
import { Text, useWindowDimensions, View } from 'react-native';
import { useRouter } from 'expo-router';
import { JournalInput } from '@/components/journal-input';
import { LinkAction, Page, Primary, Reveal, Tap } from '@/components/journal';
import { butterHatch } from '@/constants/tokens';
import { Sketch } from '@/components/journal-art';
import { useJournal } from '@/hooks/use-journal';
import { getApiBaseUrl } from '@/services/api';
import { setAuthToken } from '@/hooks/use-auth-token';
import { setRefreshToken, setUserProfileRaw } from '@/storage/auth-storage';
import { DISPLAY_NAME_MAX_UNITS, getDisplayNameUnits, trimDisplayNameToMax } from '@/utils/display-name';

export default function RegisterScreen() {
  const router = useRouter();
  const { c, s } = useJournal();
  const { height, width } = useWindowDimensions();
  const [phone, setPhone] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [gender, setGender] = useState<string>();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const apiBaseUrl = getApiBaseUrl();
  const displayNameUnits = getDisplayNameUnits(displayName.trim());

  const handleRegister = async () => {
    if (!phone.trim() || !password) {
      setError('请输入手机号和密码');
      return;
    }

    setError('');
    setIsSubmitting(true);

    try {
      const resp = await fetch(`${apiBaseUrl}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          phone: phone.trim(),
          password,
          gender,
          display_name: displayName.trim() || undefined,
        }),
      });

      const data = await resp.json();

      if (!resp.ok) {
        setError(data?.error || '注册失败，请检查输入信息');
        return;
      }

      await setRefreshToken(data.refresh_token || null);
      await setUserProfileRaw(JSON.stringify(data.user || {}));
      await setAuthToken(data.access_token || null);
      router.replace('/(tabs)');
    } catch (err) {
      console.error('[Register] failed:', err);
      setError('网络异常，请稍后重试');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Page contentStyle={{ justifyContent: 'center', paddingHorizontal: 26, gap: 16 }}>
      <View style={{ gap: 6 }}>
        <Text style={s.meta}>拧心食伴</Text>
        <Text style={[s.title, { fontSize: 40 }]}>注册新账号</Text>
      </View>
      <Reveal style={{ alignSelf: 'center' }}>
        <Sketch name="doctor" width={Math.min(width - 60, height * 0.18, 155)} />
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
        <Text style={s.heading}>昵称</Text>
        <View style={[s.row, s.rule]}>
          <JournalInput
            value={displayName}
            onChangeText={(value) => setDisplayName(trimDisplayNameToMax(value))}
            placeholder="可填写姓名或称呼"
            placeholderTextColor={c.secondary}
            style={[s.fill, s.input]}
          />
          <Text style={s.meta}>
            {displayNameUnits}/{DISPLAY_NAME_MAX_UNITS}
          </Text>
        </View>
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
          autoComplete="new-password"
          style={[s.input, s.rule]}
          onSubmitEditing={() => {
            if (!isSubmitting) void handleRegister();
          }}
        />
      </View>
      <View style={[s.between, { flexWrap: 'wrap' }]}>
        <Text style={s.heading}>性别<Text style={s.meta}>（选填）</Text></Text>
        <View style={s.row}>
          {['男', '女', '其他'].map(option => (
            <Tap
              key={option}
              accessibilityState={{ selected: gender === option }}
              disabled={isSubmitting}
              style={{
                backgroundColor: gender === option ? butterHatch.colors.butter : c.sticker,
                paddingHorizontal: 14,
                paddingVertical: 10,
                borderRadius: butterHatch.radius.pill,
              }}
              onPress={() => setGender(gender === option ? undefined : option)}>
              <Text style={[s.text, gender === option && { color: butterHatch.colors.ink }]}>{option}</Text>
            </Tap>
          ))}
        </View>
      </View>
      {!!error && (
        <Text accessibilityRole="alert" style={s.error}>
          {error}
        </Text>
      )}
      <View style={{ gap: 10 }}>
        <Primary label={isSubmitting ? '注册中…' : '完成注册'} onPress={handleRegister} busy={isSubmitting} />
        <LinkAction
          label="已有账号？去登录"
          disabled={isSubmitting}
          onPress={() => router.replace('/login')}
        />
      </View>
    </Page>
  );
}
