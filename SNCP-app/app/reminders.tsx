import React, { useCallback, useEffect, useState } from 'react';
import { Text, View } from 'react-native';
import { Stack, useRouter } from 'expo-router';
import { JournalInput } from '@/components/journal-input';
import { Note, Page, Primary, Reveal } from '@/components/journal';
import { PageHeader } from '@/components/page-header';
import { useAuthToken } from '@/hooks/use-auth-token';
import { useJournal } from '@/hooks/use-journal';
import { createReminder, fetchReminders } from '@/services/reminders';
import type { Reminder } from '@/types/reminder';

function displayType(value: string) {
  return value === 'meal' ? '用餐' : value;
}

export default function RemindersScreen() {
  const router = useRouter();
  const token = useAuthToken();
  const { c, s } = useJournal();
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [type, setType] = useState('用餐');
  const [time, setTime] = useState('08:00');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const res = await fetchReminders(token);
      setReminders(res.reminders || []);
    } catch {
      setError('提醒列表加载失败，请稍后重试。');
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleAdd = async () => {
    if (!token || busy) return;
    setMessage('');
    setError('');
    if (!type.trim() || !/^([01]\d|2[0-3]):[0-5]\d$/.test(time.trim())) {
      setError('请填写提醒类型和有效时间，例如 08:00。');
      return;
    }
    setBusy(true);
    try {
      await createReminder(token, {
        reminder_type: type.trim() === '用餐' ? 'meal' : type.trim(),
        time_of_day: time.trim(),
        note: note || undefined,
        repeat_days: [1, 2, 3, 4, 5, 6, 7],
        enabled: true,
      });
      setNote('');
      setMessage('提醒已保存');
      await load();
    } catch {
      setError('提醒保存失败，请稍后再试。');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page contentStyle={{ gap: 22 }}>
      <Stack.Screen options={{ headerShown: false }} />
      <PageHeader title="提醒设置" onBack={() => router.back()} />
      <Note title="新增提醒">
        <Text style={s.body}>选择每天提醒的时间，给自己留一句话。</Text>
      </Note>
      <View>
        {[
          { label: '类型', value: type, set: setType, hint: '用餐' },
          { label: '时间', value: time, set: setTime, hint: '08:00' },
          { label: '备注', value: note, set: setNote, hint: '选填，例如记得吃早餐' },
        ].map(({ label, value, set, hint }) => (
          <View key={label} style={[s.row, s.rule]}>
            <Text style={s.heading}>{label}</Text>
            <JournalInput
              accessibilityLabel={label}
              style={[s.input, s.fill]}
              value={value}
              onChangeText={set}
              placeholder={hint}
              placeholderTextColor={c.secondary}
            />
          </View>
        ))}
      </View>
      {!!error && (
        <Text accessibilityRole="alert" style={s.error}>
          {error}
        </Text>
      )}
      {!!message && (
        <Reveal>
          <Text accessibilityLiveRegion="polite" style={{ color: c.green }}>
            {message}
          </Text>
        </Reveal>
      )}
      <Primary label={busy ? '正在保存…' : '保存提醒'} busy={busy} onPress={handleAdd} />
      <Text style={s.section}>已有提醒</Text>
      {!reminders.length && !error && <Text style={s.body}>暂无提醒。</Text>}
      {reminders.map((item) => (
        <View key={item.id} style={[s.row, s.rule, { paddingBottom: 12 }]}>
          <View style={s.fill}>
            <Text style={s.heading}>{displayType(item.reminder_type)}</Text>
            {!!item.note && <Text style={s.body}>{item.note}</Text>}
          </View>
          <Text style={s.title}>{item.time_of_day.slice(0, 5)}</Text>
        </View>
      ))}
    </Page>
  );
}
