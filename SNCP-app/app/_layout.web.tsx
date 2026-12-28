// 网页端根布局文件
// 主要功能：配置网页端的全局布局、主题、路由守卫
// 特别处理网页端的 localStorage 异步加载和路由守卫逻辑

import { ActivityIndicator, View } from 'react-native';
import { DarkTheme, DefaultTheme, ThemeProvider } from '@react-navigation/native';
import { useEffect, useState } from 'react';
import { Stack, useRouter, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useReducedMotion } from 'react-native-reanimated';
import { getPalette } from '@/constants/palette';
import { Asset } from 'expo-asset';

import { useAuthTokenState } from '@/hooks/use-auth-token';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { refreshSessionOnForeground } from '@/services/auth';

export default function RootLayout() {
  // 设置SEO元数据（组件级别）
  useEffect(() => {
    // 设置title
    document.title = '拧心食伴 - 膳食营养助手';

    // 设置meta标签
    const setMeta = (name: string, content: string) => {
      let meta = document.querySelector(`meta[name="${name}"]`) as HTMLMetaElement | null;
      if (!meta) {
        meta = document.createElement('meta');
        meta.name = name;
        document.head.appendChild(meta);
      }
      meta.content = content;
    };

    setMeta('description', '面向中老年与慢性病人群的饮食记录、营养分析与个性化推荐助手。');
    setMeta('keywords', '膳食记录,营养分析,健康提醒,食谱推荐,适老化');

    // iOS Web Clip（添加到主屏幕后全屏打开）
    setMeta('apple-mobile-web-app-capable', 'yes');
    setMeta('apple-mobile-web-app-status-bar-style', 'default');
    setMeta('apple-mobile-web-app-title', '拧心食伴');

    // Android/Chrome 等
    setMeta('mobile-web-app-capable', 'yes');
    setMeta('theme-color', '#F0EAD8');
    setMeta('format-detection', 'telephone=no');

    // 设置link标签（Web Clip 图标）
    const setLink = (id: string, rel: string, href: string) => {
      let link = document.querySelector(`link#${id}`) as HTMLLinkElement | null;
      if (!link) {
        link = document.createElement('link');
        link.id = id;
        link.rel = rel;
        document.head.appendChild(link);
      }
      link.href = href;
    };

    let manifestObjectUrl: string | null = null;

    try {
      const iconHref = Asset.fromModule(require('../assets/images/icon-pot-hero.png')).uri;
      setLink('oareader-apple-touch-icon', 'apple-touch-icon', iconHref);
      setLink('oareader-icon', 'icon', iconHref);

      const manifest = {
        name: '拧心食伴',
        short_name: '拧心食伴',
        start_url: '/',
        display: 'standalone',
        background_color: '#F0EAD8',
        theme_color: '#F0EAD8',
        icons: [
          { src: iconHref, sizes: '1024x1024', type: 'image/png', purpose: 'any' },
          { src: iconHref, sizes: '1024x1024', type: 'image/png', purpose: 'maskable' },
        ],
      };

      manifestObjectUrl = URL.createObjectURL(
        new Blob([JSON.stringify(manifest)], { type: 'application/manifest+json' }),
      );
      setLink('oareader-manifest', 'manifest', manifestObjectUrl);
    } catch {
      // ignore
    }

    // 设置viewport
    let viewport = document.querySelector('meta[name="viewport"]') as HTMLMetaElement | null;
    if (!viewport) {
      viewport = document.createElement('meta');
      viewport.name = 'viewport';
      document.head.appendChild(viewport);
    }
    viewport.content = 'width=device-width, initial-scale=1, viewport-fit=cover';

    return () => {
      if (manifestObjectUrl) {
        URL.revokeObjectURL(manifestObjectUrl);
      }
    };
  }, []);

  const colorScheme = useColorScheme();
  const palette = getPalette(colorScheme);
  const reduce = useReducedMotion();
  const router = useRouter();
  const segments = useSegments();
  const { token, isLoading } = useAuthTokenState();

  const [isMounted, setIsMounted] = useState(false);

  useEffect(() => {
    setIsMounted(true);
  }, []);

  useEffect(() => {
    if (!isMounted) {
      return;
    }

    const setMeta = (name: string, content: string) => {
      let meta = document.querySelector(`meta[name="${name}"]`) as HTMLMetaElement | null;
      if (!meta) {
        meta = document.createElement('meta');
        meta.name = name;
        document.head.appendChild(meta);
      }
      meta.content = content;
    };

    setMeta('theme-color', colorScheme === 'dark' ? '#24221D' : '#F0EAD8');
    setMeta('apple-mobile-web-app-status-bar-style', colorScheme === 'dark' ? 'black' : 'default');
  }, [colorScheme, isMounted]);

  useEffect(() => {
    if (!isMounted) {
      return;
    }

    const refreshIfVisible = () => {
      if (document.visibilityState === 'visible') {
        void refreshSessionOnForeground();
      }
    };

    refreshIfVisible();

    const handleVisibility = () => {
      refreshIfVisible();
    };

    window.addEventListener('focus', refreshIfVisible);
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      window.removeEventListener('focus', refreshIfVisible);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [isMounted]);

  useEffect(() => {
    if (!isMounted || isLoading) return;

    const first = segments[0];
    const inAuth = first === 'login' || first === 'register';

    if (!token && !inAuth) {
      router.replace('/login');
      return;
    }

    if (token && inAuth) {
      router.replace('/(tabs)');
    }
  }, [isMounted, isLoading, router, segments, token]);

  if (!isMounted) {
    return (
      <View
        style={{ flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: palette.paper }}
      >
        <ActivityIndicator size="large" color={palette.ink} />
      </View>
    );
  }

  return (
    <ThemeProvider value={colorScheme === 'dark' ? DarkTheme : DefaultTheme}>
      <Stack
        initialRouteName="login"
        screenOptions={{
          animation: reduce ? 'none' : 'default',
          contentStyle: { backgroundColor: palette.paper },
        }}
      >
        <Stack.Screen name="login" options={{ headerShown: false }} />
        <Stack.Screen name="register" options={{ headerShown: false }} />
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen
          name="trend"
          options={{ headerShown: false, animation: reduce ? 'none' : 'fade_from_bottom' }}
        />
        <Stack.Screen name="recipes/[postId]" options={{ headerShown: false }} />
      </Stack>
      <StatusBar style={colorScheme === 'dark' ? 'light' : 'dark'} />
    </ThemeProvider>
  );
}
