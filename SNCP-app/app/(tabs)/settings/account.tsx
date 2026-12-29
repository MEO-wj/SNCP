import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { JournalInput } from '@/components/journal-input';
import { Avatar } from '@/components/avatar';
import * as ImagePicker from 'expo-image-picker';
import { useRouter } from 'expo-router';
import { Camera, LockSimple, Phone } from 'phosphor-react-native';

import { Page, Primary } from '@/components/journal';
import { PageHeader } from '@/components/page-header';
import { Palette } from '@/constants/palette';
import { butterHatch as t } from '@/constants/tokens';
import { useAuthToken } from '@/hooks/use-auth-token';
import { usePalette } from '@/hooks/use-palette';
import { changeMyPassword, fetchMyAccount, updateMyAccount } from '@/services/account';
import { setUserProfileRaw } from '@/storage/auth-storage';
import { DISPLAY_NAME_MAX_UNITS, getDisplayNameUnits, trimDisplayNameToMax } from '@/utils/display-name';

export default function AccountDetailScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const palette = usePalette();
  const styles = useMemo(() => createStyles(palette), [palette]);

  const [displayName, setDisplayName] = useState('');
  const [phone, setPhone] = useState('');
  const [avatarUrl, setAvatarUrl] = useState<string | null>(null);
  const [avatarPreviewUrl, setAvatarPreviewUrl] = useState<string | null>(null);
  const [avatarImagePayload, setAvatarImagePayload] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [profileErrorText, setProfileErrorText] = useState('');
  const [passwordErrorText, setPasswordErrorText] = useState('');
  const [passwordSuccessText, setPasswordSuccessText] = useState('');

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  const hasPickedAvatarRef = useRef(false);

  useEffect(() => {
    if (!token) {
      return;
    }
    fetchMyAccount(token)
      .then((res) => {
        setDisplayName(trimDisplayNameToMax(res.display_name || ''));
        setPhone(res.phone || '');
        if (!hasPickedAvatarRef.current) {
          setAvatarUrl(res.avatar_url || null);
        }
      })
      .catch((error) => {
        console.error('[Account] load failed', error);
        setProfileErrorText('加载个人信息失败，请稍后重试');
      });
  }, [token]);

  const displayAvatarUrl = avatarPreviewUrl || avatarUrl;
  const displayNameUnits = getDisplayNameUnits(displayName.trim());

  const handlePickAvatar = async () => {
    setProfileErrorText('');
    const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!permission.granted) {
      setProfileErrorText('需要相册权限才能选择头像');
      return;
    }

    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.85,
      base64: true,
    });
    if (result.canceled) {
      return;
    }

    const asset = result.assets[0];
    if (!asset?.base64) {
      setProfileErrorText('头像读取失败，请重新选择');
      return;
    }

    const mimeType = asset.mimeType || 'image/jpeg';
    const payload = `data:${mimeType};base64,${asset.base64}`;
    hasPickedAvatarRef.current = true;
    setAvatarPreviewUrl(asset.uri);
    setAvatarImagePayload(payload);
  };

  const handleSave = async () => {
    if (!token) {
      return;
    }

    const nextName = displayName.trim();
    if (!nextName) {
      setProfileErrorText('昵称不能为空');
      return;
    }
    if (getDisplayNameUnits(nextName) > DISPLAY_NAME_MAX_UNITS) {
      setProfileErrorText('昵称最多 15 个计量字符，汉字按 2 个字符计算');
      return;
    }

    setSaving(true);
    setProfileErrorText('');
    try {
      const res = await updateMyAccount(
        {
          display_name: nextName,
          ...(avatarImagePayload ? { avatar_image: avatarImagePayload } : {}),
        },
        token,
      );
      await setUserProfileRaw(
        JSON.stringify({
          id: res.user.id,
          phone: res.user.phone,
          display_name: res.user.display_name,
          roles: res.user.roles || [],
          avatar_url: res.user.avatar_url || displayAvatarUrl || null,
        }),
      );
      setAvatarUrl(res.user.avatar_url || displayAvatarUrl || null);
      setAvatarPreviewUrl(null);
      setAvatarImagePayload(null);
      hasPickedAvatarRef.current = false;
      router.back();
    } catch (error) {
      const message = error instanceof Error ? error.message : '保存失败，请稍后重试';
      setProfileErrorText(message);
    } finally {
      setSaving(false);
    }
  };

  const handleChangePassword = async () => {
    if (!token) {
      return;
    }

    setPasswordErrorText('');
    setPasswordSuccessText('');

    if (!currentPassword || !newPassword || !confirmPassword) {
      setPasswordErrorText('请填写当前密码、新密码和确认新密码');
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordErrorText('两次输入的新密码不一致');
      return;
    }
    if (currentPassword === newPassword) {
      setPasswordErrorText('新密码不能与当前密码相同');
      return;
    }

    setPasswordSaving(true);
    try {
      await changeMyPassword(
        {
          current_password: currentPassword,
          new_password: newPassword,
        },
        token,
      );
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordSuccessText('密码已更新，后续登录请使用新密码');
    } catch (error) {
      const message = error instanceof Error ? error.message : '修改密码失败，请稍后重试';
      setPasswordErrorText(message);
    } finally {
      setPasswordSaving(false);
    }
  };

  return (
    <Page contentStyle={{ gap: 22 }}>
      <PageHeader title="个人信息" onBack={() => router.back()} />

      <View style={styles.card}>
        <View style={styles.avatarSection}>
          <Pressable
            style={({ pressed }) => [styles.avatarPicker, pressed && styles.avatarPickerPressed]}
            onPress={handlePickAvatar}
            accessibilityRole="button"
            accessibilityLabel="选择头像"
          >
            <Avatar uri={displayAvatarUrl} size={76} />
            <View style={styles.avatarCameraBadge}>
              <Camera size={16} color={palette.sticker} weight="bold" />
            </View>
          </Pressable>
          <View style={styles.avatarTextGroup}>
            <Text style={styles.avatarTitle}>头像</Text>
            <Text style={styles.avatarHint}>选择后会压缩裁剪再保存</Text>
          </View>
        </View>

        <View style={styles.divider} />

        <View style={styles.readonlyRow}>
          <View style={styles.readonlyIcon}>
            <Phone size={18} color={palette.secondary} />
          </View>
          <View style={styles.readonlyTextGroup}>
            <Text style={styles.fieldLabel}>手机号</Text>
            <Text style={styles.readonlyValue}>{phone || '未绑定手机号'}</Text>
          </View>
          <View style={styles.readonlyHint}>
            <LockSimple size={13} color={palette.secondary} />
            <Text style={styles.readonlyHintText}>不可修改</Text>
          </View>
        </View>

        <View style={styles.fieldGroup}>
          <View style={styles.fieldLabelRow}>
            <Text style={styles.fieldLabel}>昵称</Text>
            <Text style={styles.counterText}>
              {displayNameUnits}/{DISPLAY_NAME_MAX_UNITS}
            </Text>
          </View>
          <JournalInput
            value={displayName}
            onChangeText={(value) => setDisplayName(trimDisplayNameToMax(value))}
            style={styles.input}
            placeholder="请输入昵称"
            placeholderTextColor={palette.secondary}
          />
        </View>

        <Text style={styles.helperText}>支持修改头像、昵称和登录密码，手机号暂不支持修改。</Text>
        {profileErrorText ? <Text style={styles.errorText}>{profileErrorText}</Text> : null}
      </View>

      <Primary label={saving ? '保存中…' : '保存信息'} onPress={handleSave} busy={saving} />

      <View style={styles.card}>
        <Text style={styles.cardTitle}>修改密码</Text>

        <View style={styles.fieldGroup}>
          <Text style={styles.fieldLabel}>当前</Text>
          <JournalInput
            value={currentPassword}
            onChangeText={setCurrentPassword}
            style={styles.input}
            placeholder="请输入当前密码"
            placeholderTextColor={palette.secondary}
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
          />
        </View>

        <View style={styles.fieldGroup}>
          <Text style={styles.fieldLabel}>新密码</Text>
          <JournalInput
            value={newPassword}
            onChangeText={setNewPassword}
            style={styles.input}
            placeholder="请输入新密码"
            placeholderTextColor={palette.secondary}
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
          />
        </View>

        <View style={styles.fieldGroup}>
          <Text style={styles.fieldLabel}>确认</Text>
          <JournalInput
            value={confirmPassword}
            onChangeText={setConfirmPassword}
            style={styles.input}
            placeholder="再输入一次新密码"
            placeholderTextColor={palette.secondary}
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
          />
        </View>

        <Text style={styles.helperText}>修改后原密码会立即失效，后续登录请使用新密码。</Text>
        {passwordErrorText ? <Text style={styles.errorText}>{passwordErrorText}</Text> : null}
        {passwordSuccessText ? <Text style={styles.successText}>{passwordSuccessText}</Text> : null}

        <View style={styles.cardAction}>
          <Primary
            label={passwordSaving ? '修改中…' : '修改密码'}
            onPress={handleChangePassword}
            busy={passwordSaving}
          />
        </View>
      </View>
    </Page>
  );
}

function createStyles(palette: Palette) {
  return StyleSheet.create({
    card: {
      gap: 16,
      padding: 18,
      borderRadius: t.radius.hero,
      backgroundColor: palette.sticker,
      borderWidth: 1,
      borderColor: palette.hairline,
    },
    cardTitle: {
      fontSize: 16,
      fontWeight: '800',
      color: palette.ink,
    },
    cardAction: { marginTop: 2 },
    divider: {
      height: StyleSheet.hairlineWidth,
      backgroundColor: palette.hairline,
    },
    avatarSection: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 14,
    },
    avatarPicker: {
      width: 76,
      height: 76,
      borderRadius: 999,
      backgroundColor: palette.sheet,
      alignItems: 'center',
      justifyContent: 'center',
      borderWidth: 1,
      borderColor: palette.hairline,
      position: 'relative',
      overflow: 'visible',
    },
    avatarPickerPressed: {
      opacity: 0.85,
      transform: [{ scale: 0.98 }],
    },
    avatarCameraBadge: {
      position: 'absolute',
      right: -2,
      bottom: 2,
      width: 28,
      height: 28,
      borderRadius: 999,
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: palette.ink,
      borderWidth: 2,
      borderColor: palette.sticker,
    },
    avatarTextGroup: {
      flex: 1,
      gap: 4,
    },
    avatarTitle: {
      fontSize: 16,
      fontWeight: '800',
      color: palette.ink,
    },
    avatarHint: {
      fontSize: 12,
      color: palette.secondary,
      lineHeight: 17,
    },
    readonlyRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
      paddingHorizontal: 12,
      paddingVertical: 12,
      borderRadius: t.radius.note,
      backgroundColor: palette.paper,
    },
    readonlyIcon: {
      width: 34,
      height: 34,
      borderRadius: 999,
      alignItems: 'center',
      justifyContent: 'center',
      backgroundColor: palette.sheet,
    },
    readonlyTextGroup: {
      flex: 1,
      gap: 2,
    },
    readonlyValue: {
      fontSize: 15,
      fontWeight: '600',
      color: palette.ink,
    },
    readonlyHint: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 4,
      paddingHorizontal: 8,
      paddingVertical: 4,
      borderRadius: t.radius.pill,
      backgroundColor: palette.sheet,
    },
    readonlyHintText: {
      fontSize: 11,
      color: palette.secondary,
    },
    fieldGroup: {
      gap: 6,
    },
    fieldLabelRow: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
    },
    fieldLabel: {
      fontSize: 12,
      fontWeight: '600',
      color: palette.secondary,
      letterSpacing: 0.5,
    },
    input: {
      minHeight: 46,
      borderRadius: t.radius.detail,
      borderWidth: 1,
      borderColor: palette.hairline,
      backgroundColor: palette.paper,
      paddingHorizontal: 12,
      paddingVertical: 10,
      fontSize: 16,
      color: palette.ink,
    },
    counterText: {
      fontSize: 11,
      fontWeight: '600',
      color: palette.secondary,
    },
    helperText: {
      fontSize: 12,
      lineHeight: 18,
      color: palette.secondary,
    },
    errorText: {
      fontSize: 12,
      lineHeight: 18,
      color: palette.error,
    },
    successText: {
      fontSize: 12,
      lineHeight: 18,
      color: palette.green,
    },
  });
}
