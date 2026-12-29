# 拧心食伴 · 移动端设计与实现

## 运行效果

[交互动图](preview/motion.webp)来自本机 Expo Web 构建。以下截图使用本地模拟数据，未连接线上账户。

[首页](preview/home.png) · [饮食趋势](preview/trend.png) · [记录](preview/record.png) · [推荐](preview/recipes.png) · [我的](preview/mine.png) · [识别结果](preview/analysis.png) · [食谱详情](preview/detail.png) · [夜间模式](preview/night.png)

[餐食卡片](preview/meal-cards.png) · [选择记录](preview/meal-select.png) · [确认删除](preview/meal-confirm.png)

详见[饮食趋势与推荐交互](饮食趋势与推荐交互.md)，包含控件行为、数据来源与验证范围。

## 原始概念稿

以 402 × 874 逻辑像素排版，单屏按两倍分辨率导出。昵称、手机号、健康档案、食谱和营养估算均为排版示例。概念稿只展示日间模式，运行效果见上方链接。

## 页面与入口

- [首页](01-home.png)沿用日期和铃铛，在记录按钮下方提供观看趋势和推荐食谱入口。铃铛进入已有的提醒设置。
- [记录](02-record.png)支持拍照、相册、纯文字及图文组合。拍摄插画对应未选择图片的状态，选择后预览用户原图。
- [识别结果](05-analysis.png)展示食物核对、增删、更换、重量调整、营养估算、更新分析、选择餐次和保存。实现时保留分类搜索、常用与自定义克重、空结果手动补录、修改后提示和保存状态。参照 [识别组件](../../SNCP-app/components/ai-recognize-screen.tsx)。
- [推荐](03-recipes.png)展示默认推荐、关键词搜索和食谱入口。彩色编号卡片保留原版式，圆框内使用食谱库照片。默认推荐优先保留有图食谱。缺图或加载失败时显示默认餐具头像。向上拉动换一批，回拉取消。
- [食谱详情](06-recipe.png)展示菜系、食材、步骤和来源入口。根据返回内容展示标签、适宜人群和可选的外部链接。
- [我的](04-profile.png)保留头像、账号编辑、角色、绑定手机、健康档案、主题切换、提醒设置、当前版本和退出登录。提醒页沿用新增与查看已有提醒的流程。

底栏顺序沿用[现有导航](../../SNCP-app/components/bottom-dock.tsx)。登录、注册、账号编辑、档案表单、提醒管理、弹窗和深色界面不在原始概念稿中。

## 风格与复用

[原始指南](https://stringers.io/styles/cards/butter-hatch.md)原文保存在[根目录](../../DESIGN.md)，用于核对颜色、字体、间距和组件规格。[原始参考图](https://stringers.io/styles/refs/butter-hatch.jpg)用于校准线稿、纸面、书签、图版和波浪线。中文按指南使用苹方，数字使用 Georgia。图标取自本机 Lucide，仅用于概念排版。

[统一设计变量](../../SNCP-app/constants/tokens.ts)导出 butterHatch 常量。[主题色](../../SNCP-app/constants/palette.ts)负责日夜模式，[共享样式](../../SNCP-app/hooks/use-journal.ts)负责间距、字号和阴影。移动端保留 Expo、React Native 与 TypeScript。管理端的 Vite 配置未改动，项目没有新增运行时依赖。

新增页面优先复用 [Page、JournalHeader、Primary、Tap、Reveal](../../SNCP-app/components/journal.tsx)。页面滚动区与底栏分开布局，较短屏幕优先保留操作按钮。插画通过[静态资源与裁切组件](../../SNCP-app/components/journal-art.tsx)复用，参照 [React Native 静态图片文档](https://reactnative.dev/docs/0.81/images)。

## 交互与动效

模板定义了选中波浪线、纸张、贴纸和操作层级。以下时长为本项目的实现参数，按毫秒维护在统一设计变量中。

- 底栏由 Expo Router 管理，切换时淡入，选中波浪线在 180 毫秒内展开。页面保留未提交的输入和上一次搜索。
- 操作按钮在 90 毫秒内缩至 96.7%，松开后在 150 毫秒内恢复。内容入场用 240 毫秒，食物和重量选择器用 280 毫秒。
- 识别、分析、保存分别显示进度。分析失败可在原结果上重试，修改后暂时隐藏过期建议。保存成功后清空输入并显示确认。
- 复用 [Expo 的 Reanimated 集成](https://docs.expo.dev/versions/v54.0.0/sdk/reanimated/)和[减少动态效果设置](https://docs.swmansion.com/react-native-reanimated/docs/guides/accessibility/)。开启后跳过入场位移、按钮缩放和页面渐变。

## 本地验证范围

在 SNCP-app 下执行 npm ci、npx tsc --noEmit、npm run lint 和 npx expo export --platform all。使用本地模拟接口在 Chromium 的 320 × 640 与 402 × 874 视口验证登录、四栏切换、记餐草稿、相册选图、食物增删、克重修改、分析重试、保存、推荐搜索、食谱详情、主题切换、提醒和退出。原生平台只验证资源打包，真机权限、触觉反馈和真实后端联调仍待验证。

## 内置图像生成工具提示词（中文整理）

### [陪伴医生与日常场景](../../SNCP-app/assets/butter-hatch/companion.png)

以 Butter Hatch 参考图为笔触参考，为拧心食伴创作四幅独立插画。横向三比二画布，白底，隐形两行两列等分，四周留白。用近黑色圆头钢笔线、少量平行排线和略微错位的奶油黄套色。不要文字、界面、猫、其他动物、渐变或阴影。

左上画短黑发、圆眼镜、白大褂、戴听诊器的年轻女医生，双手递来一碗有煎蛋和蔬菜的米饭，桌上有筷子、番茄和条纹桌布。右上俯视双手用横屏手机拍餐盘，屏内外是同一份饭菜。左下是同一位医生，手持黄色档案夹微笑挥手。右下是配有书签的食谱和番茄、胡萝卜、绿叶。

### 原始概念稿素材 [六道食物](../../SNCP-app/assets/butter-hatch/food.png)

参考原图食谱图版与上一张的钢笔风格。横向三比二画布，白底，隐形三列两行，六幅等大独立插图。用黑色圆头线、白色填充和稀疏排线，略俯视，缩小后仍易辨认。不要文字、人物、动物吉祥物、颜色、阴影、边框和分隔线。

上排依次画椭圆盘中的葱丝蒸鱼、碗装番茄炒蛋、竹蒸笼里的两个包子。下排依次画筷子挑起的鸡蛋面、西兰花配煎鸡胸肉、搭配香蕉片和莓果的燕麦粥。
