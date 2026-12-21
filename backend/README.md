# 校园社团管理核心后端

Python 3.11+、FastAPI、MySQL 8。实现 `docs/api.md` 标记的 68 个接口。`/docs` 提供可交互接口说明。`backend/` 与前端在同一 Git 仓库中。

第 7 组多人联调采用共享开发数据库时，见 [共享数据库说明](./SHARED_DATABASE.md)。它与每位组员本机的独立测试库分开。

组员连接现有共享数据库的首次配置、日常启动和停止步骤见项目 README 的 [Windows 章节](../README.md#windows-启动共享开发数据库) 或 [macOS 章节](../README.md#macos-启动共享开发数据库)。Mac 虚拟环境的 Python 路径为 `.venv/bin/python`；下方 PowerShell 命令中的 `.venv\Scripts\` 路径仅用于 Windows。共享库日常启动无需执行下方本地建库、迁移或初始化命令。

需要独立本地数据库（例如运行自动化测试）时，可使用 `compose.yaml` 启动专用 MySQL。容器仅监听本机 `127.0.0.1:3307`，数据保存在 Docker 命名卷 `campus-club-mysql-data` 中；停止或重启容器不会清除业务数据。Git 只保存编排、迁移和初始化脚本，不保存数据卷与密码。

## 本地准备（PowerShell）

在 `backend/` 中安装依赖并自动生成本机凭据，然后启动 Docker MySQL、创建业务库和独立测试库：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m app.local_db prepare
docker compose --env-file .env.mysql -f compose.yaml up -d
.\.venv\Scripts\python.exe -m app.local_db provision
.\.venv\Scripts\alembic.exe -c alembic.ini upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8080
```

`prepare` 只在第一次运行，生成 `.env.mysql`、`.env`、`.env.test`；文件已存在时会拒绝覆盖。`provision` 可重复执行，只管理两个项目数据库和专用用户。之后重启数据库只需运行 `docker compose --env-file .env.mysql -f compose.yaml up -d`。数据库容器启动后，再启动后端服务即可。停止数据库可运行 `docker compose --env-file .env.mysql -f compose.yaml stop`，数据仍保留。

如果不用 Docker，先在已有 MySQL 实例中创建两个**独立**的空数据库。数据库创建只需执行一次。测试库会在测试前清理本项目的业务表，绝不能与业务库共用。

```sql
CREATE DATABASE campus_club CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE campus_club_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

在 `backend/` 下创建 `.env`，以 `.env.example` 为模板，填入能访问 `campus_club` 的 `DATABASE_URL` 和随机生成的 `TOKEN_SECRET`。账号密码写入此文件，不提交 Git。测试时按 `.env.test.example` 创建 `.env.test`，填入只访问 `campus_club_test` 的 `TEST_DATABASE_URL`。若密码包含 `@`、`:` 等字符，需要对 URL 中的密码部分进行 URL 编码。创建随机密钥示例：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

已有 MySQL 的迁移与启动命令：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\alembic.exe -c alembic.ini upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8080
```

迁移记录在 `migrations/versions/`；启动服务不会自动建表或重置数据。`app.seed` 需要**显式**执行，可重复运行且不会覆盖已有记录。演示账号：学生 `2024001`、社长 `2021002`、管理员 `admin`，密码均为 `123456`。演示学籍另含可注册账号 `2024099` / `zhangsan@campus.edu.cn` / `张三` 和 `2024100` / `lisi@campus.edu.cn` / `李四`。这些凭据仅用于课程演示。

## 与前端联调

前端默认继续使用 mock。在 `frontend/` 目录新建 `.env.development.local`：

```text
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://127.0.0.1:8080
```

在 `frontend/` 中重启 `npm run dev`，访问 `/test/hello`，其 `source` 应为 `server`。再检查登录、社团广场与顶部搜索框。搜索页可以用真实数据筛选社团和活动，登录后可以查看和管理本人搜索历史。

## 活动热度榜

本地数据库需在 `backend/` 下执行 `alembic upgrade head`，迁移 `0008` 新增 `activity_views` 表，并将报名时间精度提高到微秒。共享库由部署维护者按原流程升级。已有的有效报名按报名时间计分，历史浏览和搜索来源无法回填。统计规则见 [接口文档](../docs/api.md) 第 5.2 节。

## AI 知识库与问答

数据库需升级至迁移 `0006`。`0004` 新建知识库、问答、消息与审计所用的五张表，`0005` 新增每日用量表，`0006` 新增搜索历史表。共享开发库与课程网站使用同一个数据库，由部署维护者执行迁移，脚本先创建加密备份再升级共享库。

组员在升级完成后（可用网站 `version.json` 的提交号核对）更新本机：

1. 在项目根目录 `git pull`。
2. 在 `backend/` 重新安装依赖（新增 `pypdf`、`python-docx`、`python-multipart`，`httpx` 改为运行依赖）：macOS／Linux 用 `./.venv/bin/python -m pip install -e '.[dev]'`，Windows 用 `.\.venv\Scripts\python.exe -m pip install -e '.[dev]'`。
3. 在 `frontend/` 运行 `npm ci`。
4. 重启后端和前端。若升级尚未完成就使用新代码，只有 AI 问答与知识库页面会报错，其他功能不受影响。

`LLM_API_KEY` 只写在本机 `backend/.env`，不要提交或发到群里。

模型配置见 `.env.example` 的 `LLM_*`，走 OpenAI 兼容接口；`LLM_API_KEY` 留空时问答返回“AI 功能暂未启用”，上传、检索、审计仍可用。流式问答（`POST /api/ai/chat/stream`）另受 `LLM_STREAM_MAX_SECONDS`（总时长上限，默认 120 秒）限制，单次读取超时仍用 `LLM_TIMEOUT_SECONDS`。`KB_*` 为检索与 pdf 解析限制。资料切片存入数据库，提问时相关片段会发送给所配置的模型平台。部署限制见 [部署限制](../docs/deployment-limits.md)。

`LLM_USER_DAILY_LIMIT` 默认 20 次。普通和流式问答按账号共用北京时间自然日的额度，开始模型调用前通过独立的 MySQL 事务扣次。

### 检索：标题命中与追问拼接

问答检索时，先在用户**有权访问**的文档里按标题匹配（规则见 [docs/api.md](../docs/api.md) 7.4），再做正文全文检索；短追问（默认 15 字以内，`KB_FOLLOWUP_MAX_CHARS`，0 表示关闭）检索时会拼上上一轮用户问题。两者都不放宽权限：标题匹配在 `document_filter` 之后进行，上一轮问题来自服务端已校验的可用历史。

### 平台数据与网站使用说明

除知识库文档外，问答会按关键词规则带入网站公开信息：社团、活动、公告、招新和网站使用说明，规则、条数与字数上限见 [docs/api.md](../docs/api.md) 7.0。取数代码在 `app/platform_data.py`，不接收用户，所有角色结果相同；草稿、已下架、已删除的活动不会带入，也不含任何个人数据。这些文本同样会发送给所配置的模型平台。网站使用说明在 `app/site_guide.py`，**改功能时同步改这里**，`tests/test_site_guide.py` 会核对其中的关键数字。

### 调整检索阈值

`scripts/kb_scores.py` 打印一个问题命中的各片段所属文档标题和相关度分数，用于确定 `KB_MIN_SCORE`。只读、不写文件、不打印正文，只接受本机数据库（拒绝共享库隧道端口）。先让 `DATABASE_URL` 指向本机库，再运行：

```bash
.venv/bin/python scripts/kb_scores.py "例会什么时候举行" --account 2024001
```

分别试几个应当命中和不应命中的问题，阈值取在两组分数之间。分数随知识库内容变化，资料增减后应重新观察。输出含文档标题，不要提交到仓库。

## 检查与测试

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pytest -q
```

测试不调用真实模型，且禁止连接本机以外的地址。仅在测试库配置就绪时执行的用例包含数据持久化、权限隔离、完整业务流程和并发报名。未设置 `TEST_DATABASE_URL` 时，它们会标为 `skipped`，并不意味着已通过。若配置了测试库但数据库不可访问，测试会失败而不会跳过。测试代码只允许数据库名为 `campus_club_test`，并且不自动创建或删除整个数据库。

数据库错误会被统一转换成响应，服务日志不会输出连接 URL 或密码。活动完成状态由服务内定时任务维护，单次更新可重复运行；多进程部署时应改为独立定时工作进程。

## 管理员功能与迁移 0002

同步 2026-11-18 远程代码后，迁移链为 `0001 → 0002（管理员）→ 0003（场地预约）`。远程原预约迁移与本地管理员迁移重用了 `0002` 编号，因此合并时将预约迁移调整为 `0003`。同日已按用户要求先备份共享库，再升级至 `0003` 并初始化两条演示场地；组员不需要重复迁移或初始化，详见 [共享库升级记录](./SHARED_DATABASE.md#2026-11-18-场地预约升级)。独立部署仍需由维护者先备份，再运行迁移。

如果其他独立数据库曾使用远程原版预约迁移 `0002`，它的版本号含义与本地不同，不能仅凭版本号直接升级或 stamp。应先核实是否存在 `users.is_active`、管理员约束及场地表，再由维护者安排兼容升级，避免误改已有数据。

`/api/admin/users` 提供学生与社长的分页查询、姓名邮箱编辑和账号启禁用；`/api/admin/clubs` 提供社团查询及社长任命。均要求管理员权限，不返回密码哈希或 Token，也不能修改管理员账号。任命接口必须提交 `userId` 和 `expectedPresidentId`，首次任命后者为 `null`；社长已被他人更换时返回冲突并要求刷新。

迁移 `0002` 增加账号启用字段、社长归属唯一约束与角色归属检查。升级前先备份，再使用迁移账号运行 `alembic upgrade head`；应用账号没有结构修改权限。迁移会检查已有社长、归属和所有者成员关系，发现不一致时中止，维护者应核实并修复后重试。它不会自动重置数据或任命社长，现有账号默认启用。

交接在一个事务中锁定社团及相关用户，更新新旧角色与成员、通过候选人的待审核申请并生成通知、撤销双方会话。禁用账号与登录签发会话使用相同用户锁；重新启用不会恢复旧 Token。本人修改密码沿用 `/api/user/password` 并撤销全部会话。具体契约见 [docs/api.md](../docs/api.md)，验收与共享库升级记录见 [管理员功能交付说明](../docs/admin-management.md)。

新增的 `tests/test_admin_mysql.py` 使用同一个独立测试库配置，覆盖迁移、回滚、权限、历史保留及交接并发；不能指向共享业务库。测试会清理测试库中的项目表，不应与其他组员同时使用同一测试库。
