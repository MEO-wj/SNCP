import React, { type PropsWithChildren } from 'react';
import { ScrollViewStyleReset } from 'expo-router/html';

export default function Html({ children }: PropsWithChildren) {
  return (
    <html lang="zh-CN">
      <head>
        <meta charSet="utf-8" />
        <meta httpEquiv="X-UA-Compatible" content="IE=edge" />
        <title>拧心食伴 - 膳食营养助手</title>
        <meta
          name="description"
          content="面向中老年与慢性病人群的饮食记录、营养分析与个性化推荐助手。"
        />
        <meta name="keywords" content="膳食记录,营养分析,健康提醒,食谱推荐,适老化" />

        <meta
          name="viewport"
          content="width=device-width, initial-scale=1, viewport-fit=cover"
        />

        {/* iOS Web Clip（添加到主屏幕后全屏打开） */}
        <meta name="apple-mobile-web-app-capable" content="yes" />
        <meta name="apple-mobile-web-app-status-bar-style" content="default" />
        <meta name="apple-mobile-web-app-title" content="拧心食伴" />
        <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />

        {/* Android/Chrome 等 */}
        <link rel="manifest" href="/manifest.webmanifest" />
        <meta name="mobile-web-app-capable" content="yes" />
        <meta name="theme-color" content="#F0EAD8" />
        <meta name="format-detection" content="telephone=no" />

        <ScrollViewStyleReset />
        <style>{`
          input:focus, textarea:focus {
            outline: none !important;
            box-shadow: none !important;
            -webkit-tap-highlight-color: transparent;
          }
        `}</style>
      </head>
      <body>{children}</body>
    </html>
  );
}

