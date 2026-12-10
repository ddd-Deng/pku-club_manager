# 校园社团管理系统（基础 V1.0）

软件工程课程小组项目，前后端按目录分工，由同一个 Git 仓库管理。

## 项目结构

```text
frontend/          # Vue 前端工程
  src/             # 页面、组件、路由、接口调用、类型、mock
  package.json     # 前端依赖与运行命令
  vite.config.ts   # 前端构建和开发服务配置
backend/           # FastAPI + MySQL 后端工程
  app/             # 接口、业务、权限和数据库模型
  migrations/      # Alembic 数据库迁移
  tests/           # 后端测试
  scripts/         # 共享数据库部署与维护脚本
docs/              # 前后端共同接口契约、设计资料
scripts/           # 项目级辅助脚本
  dev.py           # Windows 本机服务启动与停止逻辑
  start.cmd        # 双击启动
  stop.cmd         # 双击停止
CLAUDE.md          # 项目开发规则
.editorconfig      # 前后端共同的编辑器规则
.gitignore         # 全仓库忽略规则
```

前端源码使用标准的 `frontend/src/` 结构；入口、依赖、锁文件、环境配置和构建产物均位于 `frontend/`。源码迁移不改变接口地址或用户权限。

## 启动前须知

以下两套步骤均连接第 7 组服务器上的共享开发数据库：前后端运行在自己的电脑上，通过 SSH 隧道访问 MySQL。本机不需要安装 MySQL 或 Docker。共享库已由维护者建表并初始化，组员首次使用也无需重复执行建库、迁移或演示数据初始化。

先下载或克隆本仓库的 `main` 分支，并进入包含 `frontend/`、`backend/` 和 `scripts/` 的项目根目录。**下面每个独立命令块、每个新终端均以项目根目录为起点**；命令块内部的 `cd` 会继续改变当前目录。前后端依赖应在各自电脑重新安装，不复制其他电脑的 `.venv` 或 `node_modules`。

按操作系统选择：[Windows 启动](#windows-启动共享开发数据库) / [macOS 启动](#macos-启动共享开发数据库)。两者均按“首次准备 → 每次启动 → 停止”说明。配置文件只保存在本机，不提交 Git；共享库权限、迁移、备份和服务器恢复见 [共享数据库说明](./backend/SHARED_DATABASE.md)。

## Windows 启动（共享开发数据库）

### 首次准备

**1. 安装并检查运行环境。** 安装 Python 3.11+、Node.js（本项目已在 22 / 24 验证）、npm 9+ 和 Windows OpenSSH 客户端，并取得第 7 组 SSH 登录权限。安装后重新打开 PowerShell，在项目根目录检查：

```powershell
python --version
node --version
npm.cmd --version
ssh -V
```

如果命令不存在，先完成对应软件安装及 PATH 配置；确认 `python` 指向 3.11 或更新版本。下面使用 `npm.cmd` 调用 Windows 的 npm 入口，无需激活 Python 虚拟环境。

**2. 安装前后端依赖，并创建本地配置。** 在 PowerShell 中从项目根目录执行：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
cd ..
npm.cmd --prefix frontend ci
scp -P 1021 group7@8.130.213.80:campus-club-mysql/etc/app.env backend/.env.shared
if (-not (Test-Path frontend/.env.development.local)) {
  Copy-Item frontend/.env.development frontend/.env.development.local
}
```

复制模板时会保留已有配置。首次连接服务器时确认服务器指纹；未配置公钥登录时输入服务器密码。下载的 `backend/.env.shared` 包含应用数据库连接信息，不包含 SSH 密码。

**3. 填写后端配置。** 用编辑器打开 `backend/.env`，将 `DATABASE_URL` 完整替换为 `backend/.env.shared` 中的值。确认地址为本机 `127.0.0.1:13307`、数据库名为 `campus_club`；模板中的 `3306` 和 `CHANGE_ME` 不能直接用于连接共享库。生成自己的 Token 密钥：

```powershell
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

将输出填入 `backend/.env` 的 `TOKEN_SECRET`，替换占位值，保存文件。保留模板中的本机 CORS 配置即可。`backend/.env` 不会随 Git 下载，所以每台新电脑都要完成此步骤。

**4. 切换前端到真实接口。** 编辑 `frontend/.env.development.local`，设置并保存：

```text
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://127.0.0.1:8080
```

首次准备到此完成。日常使用直接按下一节启动；依赖文件变化时再安装相应依赖。

### 每次启动

**一键启动：** 进入项目的 `scripts/` 文件夹，双击 **`start.cmd`**；也可以从项目根目录的 PowerShell 执行：

```powershell
.\scripts\start.cmd
```

脚本自动建立 SSH 隧道、检查数据库、启动本机后端和前端，并打开浏览器。使用时需要联网；没有可用公钥时会打开 SSH 窗口，让你输入服务器密码，并保持窗口运行。已有项目服务会被复用；前端入口和页面模块都能加载才算启动成功，模块加载异常时会自动重启本项目的前端。启动时显式指定前端目录与 Vite 配置。新启动的前端使用真实接口；复用手动启动的前端时沿用其原配置，切换模式后应重启。

**手动启动：** 若需要分别开发或排查问题，可以使用以下方式替代一键启动。打开三个本机 PowerShell 窗口，每个都从项目根目录开始。

终端 1：建立 SSH 隧道并保持运行。直接在本机执行，不必先登录到服务器终端；连接后没有输出、持续等待是正常现象。

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:13307:127.0.0.1:13307 -p 1021 group7@8.130.213.80
```

终端 2：启动后端。

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

终端 3：启动前端。

```powershell
cd frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

### 停止

一键启动后，双击 **`scripts/stop.cmd`**，或从项目根目录执行：

```powershell
.\scripts\stop.cmd
```

停止入口核对进程身份和创建时间，结束本项目的前端、后端及 SSH 隧道，包括之前手动启动的对应服务；服务器共享数据库继续运行。无关进程占用端口时，启动入口会报错，不会结束它。启动失败只清理本次新启动的进程。日志和进程记录位于被 Git 忽略的 `.dev.local/`。

如果采用三个终端手动启动，也可以先在前端、后端终端按 `Ctrl+C`，再在 SSH 隧道终端按 `Ctrl+C`。

## macOS 启动（共享开发数据库）

### 首次准备

**1. 安装并检查运行环境。** 安装 Python 3.11+、Node.js（本项目已在 22 / 24 验证）和 npm 9+，并取得第 7 组 SSH 登录权限。在 macOS 的“终端”中，从项目根目录检查：

```bash
python3 --version
node --version
npm --version
ssh -V
```

**2. 安装前后端依赖，并创建本地配置。** 从项目根目录执行：

```bash
cd backend
python3 -m venv .venv
./.venv/bin/python -m pip install -e '.[dev]'
cp -n .env.example .env
cd ..
npm --prefix frontend ci
scp -P 1021 group7@8.130.213.80:campus-club-mysql/etc/app.env backend/.env.shared
cp -n frontend/.env.development frontend/.env.development.local
```

`cp -n` 保留已有配置。首次连接服务器时确认服务器指纹；未配置公钥登录时输入服务器密码。下载的 `backend/.env.shared` 包含应用数据库连接信息，不包含 SSH 密码。

**3. 填写后端配置。** 编辑 `backend/.env`，将 `DATABASE_URL` 完整替换为 `backend/.env.shared` 中的值。确认地址为本机 `127.0.0.1:13307`、数据库名为 `campus_club`；模板中的 `3306` 和 `CHANGE_ME` 不能直接用于连接共享库。生成自己的 Token 密钥：

```bash
backend/.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

将输出填入 `backend/.env` 的 `TOKEN_SECRET`，替换占位值，保存文件。保留模板中的本机 CORS 配置即可。`backend/.env` 不会随 Git 下载，所以每台新电脑都要完成此步骤。

**4. 切换前端到真实接口。** 编辑 `frontend/.env.development.local`，设置并保存：

```text
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://127.0.0.1:8080
```

首次准备到此完成。日常使用直接按下一节启动；依赖文件变化时再安装相应依赖。

### 每次启动

`scripts/start.cmd`、`scripts/stop.cmd` 和当前的 `scripts/dev.py` 仅支持 Windows。Mac 使用下面的三个本机终端窗口或标签页，每个都从项目根目录开始。

终端 1：建立 SSH 隧道并保持运行。直接在 Mac 本机执行，不必先登录到服务器终端；连接后没有输出、持续等待是正常现象。

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:13307:127.0.0.1:13307 -p 1021 group7@8.130.213.80
```

终端 2：启动后端。使用虚拟环境中的 Python，不需要另行激活环境。

```bash
cd backend
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

终端 3：启动前端。

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

### 停止

先在前端、后端终端按 `Control+C`，再在 SSH 隧道终端按 `Control+C`；服务器共享数据库继续运行。macOS 命令已核对语法和配置路径，尚未在真实 Mac 上实机验证。

## 访问与连通性检查

两个系统启动后使用相同地址：

- 前端页面：`http://127.0.0.1:5173/`。
- 后端接口文档：`http://127.0.0.1:8080/docs`。
- 连通性接口：`http://127.0.0.1:8080/api/test/hello`，响应的 `data.source` 应为 `server`。也可在前端 `/test/hello` 页面检查真实接口连接。

SSH 隧道提示端口已占用时，先检查是否已有隧道运行。若数据库不可用，确认隧道、本地配置以及服务器状态；服务器停机后由维护者按共享数据库说明恢复。若维护者改用 `14307`，隧道和 `DATABASE_URL` 的端口需同时调整。

切换到目录结构不同的 Git 分支前，先停止本机服务，切换完成后重新启动。若页面出现 `Failed to resolve import` 或 Vue 插件错误，在 Windows 上重新运行 `scripts/start.cmd` 会检查模块并恢复异常前端；macOS 手动停止并重启前端，再刷新浏览器。

## 仅开发前端 mock 页面

前端默认使用 mock。如果只开发前端模拟页面，在 `frontend/.env.development.local` 设置 `VITE_USE_MOCK=true`，然后只执行相应系统的前端手动启动命令，无需后端或 SSH 隧道。Windows 一键入口会为新启动的前端设置真实接口，因此 mock 开发使用手动方式。

前端本地配置改动后需重启前端。完整页面状态和开发命令见 [frontend/README.md](./frontend/README.md)。独立本地数据库、迁移和自动化测试步骤见 [backend/README.md](./backend/README.md)；测试使用每位组员独立的 `campus_club_test`，不清理共享开发库。

## 实现状态与协作

- 后端已实现 68 个接口，覆盖认证、个人中心、社团、活动、场地物资预约、通知、综合搜索、连通性测试、管理员账号管理与社长任命，以及知识库与 AI 问答（数据库升级至 0006，问答另需配置模型密钥）。
- 前端已实现登录注册、首页、社团广场、社团详情、活动详情、申请入社、个人中心、社团管理后台五个分区（资料 / 活动 / 招新审核 / 成员 / 场地物资预约）与连通性页面。可在 `/search` 搜索公开社团和活动，登录后可管理自己的搜索历史。AI 问答页面与浮窗、社团知识库管理、系统管理员的知识库与 AI 审计页面已实现（待审核）；消息通知页面状态见 frontend/README.md。系统管理员账号管理、社长任命与本人改密功能也已保留。
- 邮件找回尚未实现。AI 问答的配置、限制与手工检查见 [docs/api.md](./docs/api.md) 第 7 章、[docs/deployment-limits.md](./docs/deployment-limits.md) 和 [docs/ai-smoke-test.md](./docs/ai-smoke-test.md)。

共同接口契约见 [docs/api.md](./docs/api.md)，开发规则见 [CLAUDE.md](./CLAUDE.md)。小组成员从共同基线创建功能分支，检查并审查后合并；结构迁移由维护者统一执行。

所有 npm 命令在 `frontend/` 下执行，也可在项目根目录使用 `npm --prefix frontend run lint`、`npm --prefix frontend run type-check`、`npm --prefix frontend run build`。Git 操作仍在项目根目录执行。依赖、构建产物、本地密码配置及数据库备份都不提交。

## 课程服务器网站部署

网站使用生产构建（关闭 mock、接口地址为同源 `/api`），通过 `app.website:create_website` 同时提供前端页面和现有后端接口。组员无需在自己的电脑上运行前后端；网站进程在服务器上运行并连接现有共享开发库。该部署用于课程试用，仍与本地开发共享业务数据。

服务器部署目录为 `/home/group7/campus-club-web/`，`releases/` 保存各次代码和构建产物，每个版本有独立 `.venv`；`current` 指向正在运行的版本。仅上传后端代码、迁移文件与前端 `dist/`，本地 `.env`、数据库备份及密码不上传进代码包。网站使用服务器原有应用数据库配置，并在部署目录保存独立的私密 `token.key`，不在更新版本时重新生成。

维护者通过 SSH 执行以下命令（服务器中执行）：

```bash
python3 ~/campus-club-web/server_web.py status
python3 ~/campus-club-web/server_web.py start
python3 ~/campus-club-web/server_web.py restart
python3 ~/campus-club-web/server_web.py stop
```

### 让线上 AI 问答可用（模型配置）

服务器上的网站默认没有模型密钥，AI 页面会显示“AI 功能暂未启用”。模型配置放在服务器上的一个私有文件 `~/campus-club-web/llm.env`，由 `server_web.py` 在启动网站时读取；它**不在仓库里**，每次自动部署重启网站后依然有效。

文件格式为每行一个 `名字=值`，只接受 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`LLM_REASONING_EFFORT`、`LLM_MAX_TOKENS`、`LLM_TIMEOUT_SECONDS`、`LLM_STREAM_MAX_SECONDS` 和 `LLM_USER_DAILY_LIMIT`。数据库地址和 token 密钥由脚本另行配置。文件权限必须是 `600`，权限过宽时脚本会忽略该文件并写入 `website.log`。读取日志只包含配置名称。

在服务器上创建（密钥只在终端里输入，不要发群里，也不要写进仓库）：

```bash
umask 077
read -rs KEY          # 回车后粘贴密钥，屏幕不显示，再按回车
printf 'LLM_API_KEY=%s\nLLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4\nLLM_MODEL=glm-5.3-flash\nLLM_REASONING_EFFORT=low\n' "$KEY" > ~/campus-club-web/llm.env
unset KEY
chmod 600 ~/campus-club-web/llm.env
python3 ~/campus-club-web/server_web.py restart
```

关闭 AI：删除该文件并 `restart`，同时到模型平台删除密钥。修改文件后也要 `restart` 才生效。服务器上运行的是 `~/campus-club-web/server_web.py` 这份副本，仓库里的 `scripts/server_web.py` 改动需要由维护者复制过去才生效。

网站监听服务器 `0.0.0.0:18087`，日志在 `~/campus-club-web/website.log`。管理脚本仅管理本组网站，不会停止共享数据库。后端意外退出时守护进程自动重启；整个 DSW 实例停止后，维护者仍需先恢复数据库再运行 `start`。

**课堂演示网址** [打开校园社团管理系统](https://definite-flinch-buzz.ngrok-free.dev)。同学直接用浏览器打开，首次看到 ngrok 提示时点击 **Visit Site**。首页和社团广场可直接浏览，登录后按原有角色权限操作。此站点与小组开发环境共用数据库，线上演示操作会写入共享库。

ngrok 在课程服务器后台运行，将账号的固定 HTTPS 域名转发到网站端口 `18087`。DSW 重启后，先恢复数据库和网站，再在服务器执行以下命令恢复入口。启动脚本存放在仓库的 `scripts/server_ngrok.sh`，服务器副本与 ngrok 程序位于同一目录。

```bash
cd ~/campus-club-web/ngrok
umask 077
nohup bash server_ngrok.sh </dev/null >>website-tunnel.log 2>&1 &
```

### 推送 main 后自动更新

提交并推送到 `main` 即可触发 [网站测试和发布](https://github.com/ddd-Deng/pku-club_manager/actions/workflows/website.yml)。GitHub 检查前端 lint、mock 测试、类型和生产构建，并在临时 MySQL 8.4 的 `campus_club_test` 上运行后端测试。全部通过后，工作流将本次提交的前后端及 Linux 依赖发布为带 `website-` 前缀的预发布包。

课程服务器约每三分钟检查一次最新 `main`，核对工作流结果、提交和包的 SHA-256，安装到新目录后再切换网站。测试失败时继续提供原版本。上线检查会读取首页、提交号和真实社团接口。应用检查失败会切回上一个版本。访问 [当前线上提交](https://definite-flinch-buzz.ngrok-free.dev/version.json) 可与 GitHub 提交号核对，GitHub 发布完成与网站完成切换之间有短暂延迟。

有新数据库迁移时先创建共享库加密备份，再用服务器已有迁移账号升级。迁移应兼容上一个应用版本。MySQL 的部分结构变更无法自动撤销，迁移中断时发布进程会暂停，维护者应检查数据库和 `~/campus-club-web/migration-in-progress` 的记录，修复后再清除此标记。线上不会运行测试清库或演示数据初始化。

DSW 整机重启后，恢复数据库、网站和上述 ngrok 入口，再在服务器执行以下命令恢复自动更新。重复启动由文件锁拦截。服务器部署脚本的安装位置为 `~/campus-club-web/deploy_website.py`，输出记录在同目录的 `deploy.log`。

```bash
cd ~/campus-club-web
umask 077
nohup python3 -u deploy_website.py </dev/null >>deploy.log 2>&1 &
```

服务器进程就绪后，临时开发检查也可使用本机 SSH 转发 `18087` 到服务器同一端口，但这只供维护者验证，不是公网部署的替代方案。

2026-11-30 已验证服务器数据库结构 `0003`、网站重启、前端资源、真实社团列表和管理员登录／退出。公网 HTTPS 入口已接通，三个预置演示账号均已用原密码登录验证。共享库中的实际角色会随任命变化，当日 `2024001` 和 `2021002` 均为社长，`admin` 为管理员。此次上线没有执行清理式数据库测试。

## 管理员功能使用

管理员登录后，从用户菜单进入“管理后台”，使用“学生账号管理”（`/admin/accounts`）查询学生与社长、修改姓名或邮箱、启用或禁用账号；使用“任命／更换社长”（`/admin/presidents`）为现有社团选择启用的学生。未入社者会自动入社，旧社长保留为普通成员。一人只能管理一个社团，禁用在任社长前必须交接。

交接会撤销新旧社长的所有登录会话，双方重新登录后获得最新权限；禁用账号会撤销其会话，重新启用不会恢复旧会话。管理员账号受保护，不在学生列表中。社长和学生不能访问上述两个管理员页面。

所有登录用户可从前台用户菜单或后台“修改密码”入口进入 `/account/password`，验证原密码后修改密码；成功后需要重新登录。管理员不能代替其他用户重置密码。mock 支持相同页面操作，刷新 mock 页面会重新加载演示数据；真实模式保存到 MySQL。

升级注意事项、测试命令与管理员验收结果见 [管理员功能交付说明](./docs/admin-management.md)。2026-11-18 已备份共享库并升级至 `0003`，新增场地、预约表及两条演示场地，原有账号、学籍和业务数据保留。本机后端已重启并通过真实接口验证；组员使用本地最新代码并重启后端即可，无需重复迁移或初始化。见 [共享库升级记录](./backend/SHARED_DATABASE.md#2026-11-18-场地预约升级)。
