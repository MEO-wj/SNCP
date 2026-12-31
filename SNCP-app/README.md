# SNCP App

`SNCP-app` 是项目的客户端，基于 Expo React Native 构建，当前同时面向 Android、iOS 和 Web。

## 目录作用

```text
SNCP-app/
├── app/         # 页面路由
├── components/  # 共享组件
├── constants/   # 常量与本地食物库
├── hooks/       # 共享 hooks
├── services/    # API 调用层
├── storage/     # 本地存储封装
├── types/       # 前端类型定义
├── utils/       # 纯工具函数
└── assets/      # 静态资源
```

## 技术栈

- Expo 54
- React 19
- React Native 0.81
- expo-router 6
- TypeScript 5.9
- SecureStore / AsyncStorage

## 页面结构

### 认证入口

- `app/login.tsx`
- `app/register.tsx`

### 主功能 Tab

- `app/(tabs)/index.tsx` 提供记餐、观看趋势和食谱推荐入口
- `app/(tabs)/record.tsx`：记餐
- `app/(tabs)/recommend.tsx`：推荐
- `app/(tabs)/settings/index.tsx`：个人中心

### 业务页面

- `app/trend.tsx` 按七天查看已记录的饮食趋势
- `components/ai-recognize-screen.tsx` 识别并记录餐食
- `app/reminders.tsx`
- `app/recipes/[postId].tsx`

### 管理页

App 内管理后台已下线，管理能力迁移到独立 Web 后台 `SNCP-admin/`（内网访问）。App 仅保留用户角色展示与更新弹窗中的管理员「撤销本次更新」能力。

## 服务层约定

前端不直接拼业务逻辑到页面里，接口请求统一收敛到 `services/`：

- `services/auth.ts`：前台会话刷新
- `services/account.ts`：当前用户信息和密码修改
- `services/profile.ts`：健康档案与目标
- `services/meals.ts` 保存餐次并按用户当地日期查询饮食趋势
- `services/recipes.ts`：食谱
- `services/reminders.ts`：提醒
- `services/admin-dashboard.ts`：仅保留管理员撤销应用更新的接口
- `services/ai.ts`：AI 能力调用

## 本地启动

### 安装依赖

```bash
npm install
```

### 环境变量

复制：

```bash
copy .env.example .env
```

核心变量：

```env
EXPO_PUBLIC_API_BASE_URL=http://127.0.0.1:4420/api
```

说明：

- Android 模拟器里如果配置成 `127.0.0.1`，服务层会自动改写成 `10.0.2.2`
- 生产构建若未注入该变量，会回退到代码中的线上默认地址

### 启动命令

```bash
npm run start
```

也可以直接：

```bash
npm run android
npm run ios
npm run web
```

## 常用开发检查

```bash
npm run lint
```

## 新人最该先看哪些文件

1. `app/_layout.tsx`
2. `app/(tabs)/_layout.tsx`
3. `services/api.ts`
4. `services/meals.ts`
5. `services/ai.ts`

## 开发注意点

- 认证状态由 `hooks/use-auth-token.ts` 管理
- token 在 App 端放 `SecureStore`，Web 端放 `localStorage`
- 页面日期相关请求会自动带时区头，别把这些头删掉
- 如果你改了接口字段，记得同步改 `types/` 和 `services/`

## 相关文档


## Android 应用内更新

登录后的正式版调用 `/api/update/check`。通过 [Expo FileSystem](https://docs.expo.dev/versions/v54.0.0/sdk/filesystem-legacy/) 下载到私有缓存。进度来自真实写入字节数，缺少文件长度时仅显示已下载大小。新版客户端没有浏览器安装路径。

[本地 Expo 模块](https://docs.expo.dev/modules/get-started/) `modules/sncp-installer` 通过 [PackageManager](https://developer.android.com/reference/android/content/pm/PackageManager) 核对包名、递增的构建号和当前签名者。首次安装可引导用户授权此来源，再通过 [FileProvider](https://developer.android.com/reference/androidx/core/content/FileProvider) 向系统安装器临时授予读取权限。取消安装后可以在弹窗继续使用已下载的文件。签名轮换需单独规划。

安装模块随下一次原生 APK 构建生效。Expo Go、旧 APK 和单独的 HBC 都无法加载尚未编入的模块。首个新版 APK 仍通过原渠道分发，下一版才能使用应用内安装。正式发版需提升 Android versionCode，沿用同一签名，配置 HTTPS API。在两份连续构建之间验证首次授权、拒绝授权、取消安装和覆盖升级。OTA 客户端接入独立于此流程。

## GitHub 直接构建 Android APK

手动触发 [Android APK · 构建与发布](https://github.com/MEO-wj/SNCP/actions/workflows/release.yml) 只运行 Android 任务。GitHub 的 Ubuntu 运行器完成 Expo Prebuild 和 Gradle 编译，使用 Android SDK 签名及验签，产物保留 30 天。手动运行不会发布 Release 或向生产后台推送文件。原有版本标签仍会额外触发 Web 和 iOS 任务，其中 iOS 继续依赖 EAS。

### 首次配置

1. 将工作流、`SNCP-app/scripts` 和应用代码合并到默认分支。GitHub 仅在默认分支包含工作流后显示手动运行入口。
2. 持有签名的维护者在本机登录 [GitHub CLI](https://cli.github.com/)，从仓库根目录运行以下命令。脚本固定写入 `MEO-wj/SNCP`，会更新同名仓库 Secrets。

```bash
gh auth login --hostname github.com
bash SNCP-app/scripts/configure-android-signing.sh
```

脚本读取 `~/.config/sncp-android/release.p12` 和 `password`，检查证书指纹后通过标准输入配置 `ANDROID_KEYSTORE_BASE64` 与 `ANDROID_KEYSTORE_PASSWORD`。密钥别名为 `sncp`，密钥和密钥库共享随机密码。私钥和密码请分开加密备份，勿提交或写入日志。GitHub Secrets 不支持取回原值。首次从原 Expo 签名迁移需用户先同步数据并卸载旧版，勿将此包作为对旧签名用户的强制覆盖升级。

### 日常构建

在 Actions 中选择该工作流，点击 Run workflow，选择可信分支，可填写版本号如 `1.5.0`。留空沿用 app.json，版本标签使用去掉 v 的标签名。构建号为 102 加当前工作流运行编号，重跑同一次运行不递增。不要重置工作流计数，迁移时需调整偏移量，确保超过已发布构建号。仓库变量 `EXPO_PUBLIC_API_BASE_URL` 可覆盖原有 API 地址，生产环境请设为 HTTPS 地址。

完成后下载 Artifacts 中的 `android-build` 并解压，将 `SNCP-版本号-构建号.apk` 上传到管理后台。配套 .sha256 用于核对文件。构建会校验包名、构建号、版本号及证书 SHA-256 指纹，禁止用调试签名替代。

参考 [GitHub 手动运行工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)、[GitHub Secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets) 和 [Android apksigner](https://developer.android.com/tools/apksigner)。
