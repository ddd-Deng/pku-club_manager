# CLAUDE.md — AI 协作开发规则（前端）

本文件是本项目给 AI（Claude / 其他代码助手）的开发约束，**每次开发都必须遵守**。
项目：校园社团管理系统（基础 V1.0）。本文件的目录、组件和样式规则只约束前端；核心后端位于 `backend/`，以 `docs/api.md` 为共同接口契约。

## 0. 硬约束

1. 技术栈固定：Vue 3 `<script setup>` + Vite + TypeScript + Vue Router + Pinia + Element Plus + Axios + ESLint + Prettier。不得擅自更换、不得引入 UI 框架替代品或状态管理替代品。
2. 用户已授权在 `backend/` 使用 Python + FastAPI + MySQL 实现核心后端、数据库迁移与测试；本阶段包括管理员学生账号管理、社长任命／更换、本人改密和真实站内综合搜索。AI 知识库与 RAG 问答（第一版关键词检索）也已授权实现，规则见下文；支持自然语言活动搜索和按本次主动填写的兴趣推荐社团，结果只取公开记录，与问答共用额度；向量检索、长期学生画像和 AiWork agent 接入不在范围。前端继续遵守现有技术栈。场地预约、邮件找回、管理员重置密码、账号创建删除及学籍白名单维护不在本阶段范围。接口变更同步 `docs/api.md`、类型和 mock。
3. 页面结构、页面名称、组件划分、跳转关系以 `docs/ui/xmind-structure.jpeg` 为准；UI 稿文字存在乱码，只参考布局 / 配色 / 风格（蓝白、卡片、圆角）。
4. 新增依赖前必须说明理由并征得确认，优先使用已有依赖。
5. 交付前必须通过：`npm run lint`（零报错）、`npm run type-check`（零报错）、`npm run dev` 可启动、涉及页面手工点检。

前端工程（含依赖、构建配置与本地环境文件）统一放在 `frontend/`；所有 npm 命令在该目录执行，Git 操作在仓库根目录执行。共同的 `.editorconfig`、接口契约和项目规则保留在根目录。

管理员账号与社长页面为 `/admin/accounts`、`/admin/presidents`，仅 `admin` 可访问；`/account/password` 为所有登录用户的本人改密页。一人最多管理一个社团，禁用在任社长前必须交接。交接与禁用撤销相关登录会话。接口权限必须由后端检查，不能仅依赖前端菜单或路由。

MySQL 自动化测试仅允许显式指定的独立 `campus_club_test`，不得清理共享开发库。共享库结构升级由维护者先备份，再使用迁移账号执行；数据不一致必须报告，不能自动清理。验收记录应区分接口、页面、mock 和真实数据库验证。

AI 知识库与问答（`docs/api.md` 第 7 章）：

- 页面为 `/ai`（登录）、全局问答浮窗（两个布局都挂载，状态在 `stores/aiChat.ts`）、社长后台“知识库”分区、`/admin/knowledge` 与 `/admin/ai-audit-logs`（仅 `admin`）。
- 可见级别四级逐级包含。读取知识库内容的后端代码必须经由 `backend/app/permissions.py` 过滤，检索用 `chunk_filter`；admin 在问答和检索中没有额外权限。权限相关改动合并前须人工审查。
- 正文查看按 `docs/api.md` 7.5.1 使用 `document_filter`、`chunk_filter` 读取有权查看的提取文本。系统管理员遵循相同的正文权限，前端按纯文本渲染并在关闭或切换账号时清理展示状态。
- 可读文档浏览按 `docs/api.md` 7.5.2 使用 `document_filter` 在分页前过滤文档，权限与检索一致。点击文档时经 7.5.1 重新校验权限并读取正文。
- 文档加入问答时只传 `documentId`，普通和流式问答在 `prepare_chat` 复用同一权限校验。当前轮的片段取自所选文档并计入 `KB_TOP_K`，随后按既有引用及历史失效规则处理。
- 综合搜索的「问 AI」打开新对话，用户主动发送时只传 `platformSource` 的类型和 ID。`prepare_chat` 按公开可见性和对话社团范围重新取数，本轮检索只使用选中的社团或活动。
- 标题检索（`backend/app/retrieval.py` 的 `title_chunks`）必须先经 `document_filter` 取可访问文档，再在其标题里匹配；追问拼接只用服务端校验过的可用历史，不得读取客户端传来的历史。
- 模型调用只经 `backend/app/llm_client.py`；平台地址、模型名、密钥只来自配置。不得读取或记录 `reasoning_content`；审计与日志只记 id、数字、枚举。
- 不读取、打印或提交任何 `.env` 文件内容；配置项只写进 `backend/.env.example`。测试用假模型和假数据，pytest 禁止联网。
- 前端上传前自行检查大小与扩展名；问答失败用固定提示并保留用户输入。回答按纯文本渲染，不使用 `v-html`。
- 问答还会带入网站公开的平台数据（社团、活动、公告、招新、网站使用说明），取数只经 `backend/app/platform_data.py`：函数不接收用户，所有角色结果相同，admin 和社长没有额外读取权；活动可见性必须使用其中的共享过滤函数（活动接口同样使用，不得另写）；不得读取个人数据（成员名单、申请、报名人员、通知、场地预约）。社团简介、活动描述等用户可编辑文本一律按不可信内容处理（`prompts.single_line`／`block`）。
- 流式问答 `POST /api/ai/chat/stream`（`docs/api.md` 7.4.1）与 `/api/ai/chat` 共用 `routes/ai.py` 的 `prepare_chat`（鉴权、权限范围、历史、检索）和 `finish_chat`（引用解析、保存、审计），流式路径不得另写权限或检索逻辑；增量经 `stream_text.CitationHold` 过滤，引用行不得出现在任何 `delta`；`llm_client` 流式只读 `delta.content`、`finish_reason`、`usage`，不读取、转发、保存或记录 `reasoning_content`；流式期间不持有数据库连接，每次问答审计恰好一条（客户端中断记 `error`／499）；前端流式请求只经 `request.ts` 的 `requestStream`，回答按纯文本渲染，以 `done` 事件为准。
- 普通与流式问答在模型调用前使用同一 MySQL 事务逻辑扣减账号额度。按北京时间自然日计数，默认每账号 20 次。超限记 `denied`／429，无来源的固定回答不占用额度。
- 网站使用说明在 `backend/app/site_guide.py`，只写代码里实际存在的功能；改功能（数字、规则、按钮文字）时同步改这里，`tests/test_site_guide.py` 会核对其中的关键数字。

## 1. 目录与命名

- 组件文件与组件名 PascalCase：`ClubCard.vue`、`StateBlock.vue`。
- 目录与路由 kebab-case：`frontend/src/views/club/`、`/clubs/:id`、`/test/hello`。
- 函数、变量 camelCase：`loadClubs()`、`errorMessage`。
- 类型定义放 `frontend/src/types/<domain>.ts`，与 `docs/api.md` 字段名严格一致；`frontend/src/types/index.ts` 统一导出。
- 视图按页面分文件夹，一页一目录：`frontend/src/views/<page>/XxxView.vue`。
- 样式类名 BEM 风格前缀化：`.club-card__title`；公共类以 `app-` 开头：`.app-container`、`.app-section-title`。

## 2. 数据层（最重要）

- 页面 / 组件**只能**调用 `frontend/src/api/<module>.ts` 导出的函数，禁止直接 import axios、禁止 import mock 数据、禁止在页面里写 URL 字符串。
- 所有请求走 `frontend/src/api/request.ts` 的 `request<T>()`：自动注入 `Authorization: Bearer <token>`、自动校验 `{ code, message, data }`、统一弹出错误提示、401 自动清登录态并跳登录页。
- mock 与真实接口必须返回**完全一致**的信封结构；`VITE_USE_MOCK` 是唯一开关，切换时页面代码零改动。
- 列表接口统一返回分页结构 `{ list, total, page, pageSize }`；查询参数统一 `page`、`pageSize`、`keyword`。
- 新增接口的固定四步：① 在 `docs/api.md` 写契约（method / path / 参数 / 响应示例 / 所需角色）② 在 `frontend/src/types` 加类型 ③ 在 `frontend/src/api` 加方法 ④ 在 `frontend/src/mock/handlers` 加 mock handler。缺任何一步都算未完成。
- mock handler 用 `mockRoute('GET', '/api/xxx/:id', handler)` 注册，需带 `/api` 前缀；业务失败 `throw new MockError(code, message)`；权限用 `requireAuth` / `requireRole` / `requireClubOwner`；分页用 `paginate()`。

## 3. 页面实现规范

- 每个数据页面必须处理三态，统一使用 `StateBlock`：`loading`（骨架屏）、`error`（失败 + 重新加载按钮）、`empty`（空数据）。
- 页面状态获取模式固定：`loading` / `errorMessage` / 数据 ref + `async function loadData()` + `onMounted(loadData)`，`catch` 里只记录 `error.message`，提示交给请求层。
- 路由跳转用 `router.push`，参数走 `query` 或 `params`，禁止拼接手写 `<a href>`。
- 布局：前台页面用 `FrontLayout`（蓝色顶部导航），后台用 `AdminLayout`（左侧边栏 + 标签分区）。新页面挂到对应布局的 children 下。
- 权限：路由 meta 用 `requiresAuth`（需登录）、`roles: ['student' | 'clubAdmin' | 'admin']`（角色限制）、`publicOnly`（登录页）。

## 4. 样式与主题

- 颜色 / 圆角 / 阴影 / 尺寸只用 `frontend/src/styles/variables.css` 的 CSS 变量（`--app-color-primary` 等），主色 `#2E7CF0`。
- 覆盖 Element Plus 主题通过变量映射（`--el-color-primary: var(--app-color-primary)`），写在 `variables.css` / `styles/index.css`，不要用 `!important` 硬盖。
- 组件样式一律 `<style scoped>`，禁止全局污染第三方类名（确需覆盖写在 `styles/index.css` 并注释原因）。
- 栅格：首页社团卡片 4 列、活动 2 列、广场 4 列，`max-width: 1200px` 居中，需带 `@media (max-width: 992px)` 降级。

## 5. TypeScript 与 ESLint

- `strict: true`，禁止 `any`（ESLint `@typescript-eslint/no-explicit-any`）；不确定类型用 `unknown` + 收窄。
- 开启 `verbatimModuleSyntax`：类型导入必须 `import type { X } from '...'`。
- 开启 `noUnusedLocals` / `noUnusedParameters`：未使用的导入、变量、参数必须删除（mock handler 用不到的 `ctx` 直接省略参数）。
- ESLint 9 flat config（`frontend/eslint.config.js`）：`js.recommended` + `typescript-eslint.recommended` + `eslint-plugin-vue` flat/recommended + `eslint-config-prettier`。格式化交给 Prettier，不要把 Prettier 塞进 lint 报错。
- Vue SFC 顺序：`<script setup>` → `<template>` → `<style scoped>`；`defineProps` 用类型声明 + `withDefaults`；`defineEmits` 用类型声明；双向绑定优先 `defineModel`。

## 6. 提交与协作

- 本机后续开发默认直接在 `main` 上修改和提交；用户未特别要求时，不新建功能分支。需要隔离开发或切换分支时，按用户的明确要求执行；合并与推送也以用户授权为准。
- commit 前缀：`feat` / `fix` / `docs` / `refactor` / `style`，中文描述，例：`feat: 社团广场增加分类筛选与分页`。
- 一次提交只做一件事；接口契约变更（`docs/api.md`）必须与前端代码同一次提交。
- 不提交 `frontend/node_modules/`、`frontend/dist/`、`frontend/.env.*.local`（见 `.gitignore`）。
- 改动前先读 `frontend/README.md` 的"页面与路由"表和 `docs/api.md`，避免重复造轮子或偏离契约。

## 7. 禁止事项

- 禁止在页面里写死假数据（假数据只存在于 `frontend/src/mock/db.ts`）。
- 禁止绕过 `request.ts` 直接发请求或自行处理 token。
- 禁止修改统一响应结构、分页结构、角色枚举值。
- 禁止把占位页面伪装成已实现（占位统一用 `PagePlaceholder` 并注明）。
- 禁止为了通过 lint 而关闭规则或加 `eslint-disable`（确有必要需在 PR 说明原因）。
