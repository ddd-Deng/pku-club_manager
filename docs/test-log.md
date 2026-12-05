# 测试记录（AI 知识库 + RAG 问答）

所有账号和数据均为测试夹具中的假数据。

## MySQL 测试运行方式

下文 `mysqltest.sh` 是会话临时目录中的脚本（未入库），等价步骤如下；两个密码在运行时随机生成，只经环境变量传递：

```bash
export MYSQL_ROOT_PASSWORD="$(openssl rand -hex 24)" MYSQL_PASSWORD="$(openssl rand -hex 24)"
docker run -d --name campus-club-ai-test -p 127.0.0.1:3307:3306 --tmpfs /var/lib/mysql \
  -e MYSQL_ROOT_PASSWORD -e MYSQL_PASSWORD -e MYSQL_USER=ci -e MYSQL_DATABASE=campus_club_test mysql:8.4.11
# 等待可连接后，在 backend/ 中：
export TEST_DATABASE_URL="mysql+pymysql://ci:${MYSQL_PASSWORD}@127.0.0.1:3307/campus_club_test?charset=utf8mb4"
export DATABASE_URL="$TEST_DATABASE_URL" TOKEN_SECRET="$(openssl rand -hex 32)" PYTHONDONTWRITEBYTECODE=1
.venv/bin/python -m pytest -q -p no:cacheprovider -rf
docker rm -f -v campus-club-ai-test
```

## 2026-12-05 · 阶段 1 · 改动前基线（`d7c2f17`）

- 命令（`backend/`，环境变量 `DATABASE_URL`、`TOKEN_SECRET` 设为占位假值）：
  `.venv/bin/python -m pytest -q -p no:cacheprovider`；`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`
- 结果：pytest 27 通过、0 失败、17 跳过（未配置测试库）；Ruff 检查与格式检查通过。
- 命令（`frontend/`）：`npm run lint`；`npm run type-check`；`npm run test:admin-mock`
- 结果：lint、类型检查无报错；mock 测试 4 通过、0 失败。

## 2026-12-05 · 阶段 1 · 契约与前端数据层（`ae9e940`）

- 命令（`frontend/`）：`npm run lint`；`npm run type-check`；`npm run test:admin-mock`；`npm run test:ai-mock`；`npm run build`；`npx vite --port 5199 --strictPort` 后用 `curl` 请求首页
- 结果：lint、类型检查无报错；admin mock 4 通过、ai mock 3 通过、0 失败；构建成功（保留原有大包提示）；开发服务器返回 HTTP 200。
- 新增用例（`frontend/tests/ai-mock.test.mjs`）：四级可见范围且 admin 无额外检索权限；admin 查看全部元数据并可上传、学生上传被拒并记 `denied`；对话仅创建者可见、审计仅 admin 可查且不含问题文本（对应第 3 节权限与对话隔离）。这些只验证 mock，不能代表真实后端。

## 2026-12-05 · 阶段 1 · 数据库环境准备中的失败

| 命令 | 结果与处理 |
|---|---|
| `docker pull -q mysql:8.4` | 失败：写入时 input/output error；当时数据盘仅剩约 117 MiB。磁盘腾出空间后继续 |
| 同上 | 失败：Docker 守护进程未运行。用 `open -a Docker` 启动 |
| 同上 | 失败：下载中断（EOF） |
| 同上，连续 3 次，`docker desktop restart` 后再 1 次 | 失败：同一镜像层校验和不匹配（推测为此前写盘失败留下的损坏缓存，未证实） |
| `docker pull -q mysql:8.4.11` | 成功。与共享开发库版本一致 |

## 2026-12-05 · 阶段 1 · 后端迁移、权限与审计（`008e08c`、`26cbd86`、`97f8241`、`759f544`；运行时尚未提交，内容相同）

- 命令（`backend/`，不配置测试库，占位假值）：`.venv/bin/python -m pytest -q -p no:cacheprovider`
  - 结果：31 通过、0 失败、59 跳过。
- 命令：`mysqltest.sh -rf`（见上）
  - 第一次：63 通过、0 失败、27 跳过。
  - 增加模型与迁移一致性用例后重跑：64 通过、0 失败、27 跳过。容器已删除。
- 27 个跳过项全部是 `tests/test_ai_api.py` 的阶段 2 骨架，**尚未实现，不算通过**。
- 命令：`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`
  - 结果：通过。首次执行 `ruff format` 时自动重排过 1 个文件。
- 新增用例与覆盖规则（第 3 节及阶段 0 答复）：
  - `test_ai_permissions.py`：四级范围矩阵（非成员只到 public；member 看不到 officer／manager；officer 看不到 manager；社长与本社 clubAdmin 看全部；admin 无额外权限）；`clubId` 只缩小范围；过滤条件位于 SQL；admin 元数据列表例外且排除已删除文档；社团不存在 1404。
  - `test_ai_audit.py`：非 id 形式的值不入库；写入失败被吞掉且日志只有异常类型；业务事务回滚时审计仍保留；非法枚举被数据库拒绝且不抛出。
  - `test_ai_migration.py`：0004 降级到 0003 再升级；ngram 全文索引可匹配中文；五张新表的模型与迁移一致。
  - `test_contract.py`：表数量由 13 改为 18。

## 未覆盖的风险

- **ngram 过于宽松**：自然语言模式下问题与片段有两个连续字符相同就可能命中，会减少“无命中”。本版不设默认分数阈值（计划增加 `KB_MIN_SCORE`，默认 0，阶段 2 实现）。
- 接口层尚未实现：上传、问答、检索、对话隔离、审计查询在真实后端上均未测试。
- 权限测试只验证过滤条件本身，尚未验证阶段 2 的检索与接口确实使用它。
- MySQL 仅在 8.4.11 上验证；CI 使用的是 `mysql:8.4` 标签。
- `request.ts` 保留非 2xx 响应业务码的改动没有自动化用例。
- 本阶段没有界面改动，未做浏览器手工点检。

## 2026-12-05 · 阶段 1 审查修订（`d582276`）

- 命令：`mysqltest.sh -rf tests/test_ai_permissions.py`（只加测试、未改实现）
  - 结果：19 通过、3 失败：`test_duplicate_member_rows_take_highest_level_in_any_order[roles0]`、同名用例 `[roles2]`、`test_soft_deleted_document_is_not_retrievable_even_with_chunks`。
  - 原因：同社团多行成员记录时后者覆盖前者；`chunk_filter` 未检查文档是否软删除。
  - 修复：取最大级别；过滤条件关联 `KbDocument.deleted_at IS NULL`。
- 命令：修复后 `mysqltest.sh -rf`（全部后端测试，提交前运行）
  - 结果：73 通过、0 失败、27 跳过（阶段 2 骨架）。临时容器已删除。
- 命令：`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`
  - 结果：通过。
- 新增 9 个用例（第 3 节权限规则）：重复成员记录取最高级别（3 个顺序）；`fail` 抛异常；`require_club` 缺失社团 1404；软删除文档的残留片段不可检索；被移除的 member／officer 只剩 public（2 个）；被拒绝的申请人只剩 public。
- 未覆盖的风险：片段的 `visibility` 与文档不一致时以片段为准，目前没有修改可见级别的接口，也没有一致性约束；阶段 2 的检索是否确实使用 `chunk_filter` 尚待接口测试。本次仅改后端，未重跑前端检查。

## 2026-12-05 · 阶段 1 审查修订二（`9c0e7db`、`bf303f3`；运行于提交前，内容相同）

- 命令：`mysqltest.sh -rf`（全部后端测试）
  - 结果：78 通过、0 失败、28 跳过（阶段 2 骨架，含本次新增的软删除检索用例）。临时容器已删除。
- 命令：`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`
  - 结果：通过。提交前 `ruff format` 自动重排过 1 个测试文件。
- 新增用例（第 3 节权限规则）：同一账号在 c-1 为 officer、c-2 为 member 时分别按各自级别检索（1 个）；同社团第二行成员记录被唯一约束拒绝（2 种顺序）；假会话返回两行时取最大级别（原参数由 3 组扩为 5 组）。
- 未覆盖的风险：软删除的检索接口层用例仅为骨架，目前只在 `chunk_filter` 层验证过；他人对话返回 HTTP 200／1404 尚无后端实现与测试。本次未改前端，未重跑前端检查。

## 2026-12-05 · 阶段 2 · 分步测试

每步提交前运行全部后端测试：`mysqltest.sh -rf`（临时 MySQL 8.4.11，结束即删除）。pytest 自本阶段起禁止连接本机以外的地址，模型全部为假实现。

| commit | 结果（通过／失败／跳过） | 该步新增覆盖 |
|---|---|---|
| `eccd6e8` | 82／0／28 | 配置默认不启用、密钥不出现在 repr、`.env.example` 变量齐全且无密钥、联网护栏 |
| `29a3f83` | 103／0／28 | 文件名净化、扩展名、大小与空文件、四种格式解析、解析失败与无文字、100 万字符、500／50 切片 |
| `46c9cb7` | 115／0／27 | 检索权限矩阵、`clubId` 缩小范围、**软删除后残留片段不可检索**（原骨架用例，已取消跳过并通过）、LIKE 退化与通配符转义、最低相关度 |
| `040a32e` | 134／0／27 | 请求只含兼容字段、`reasoning_content` 不返回不记录、各类失败与日志只含元数据、无密钥不发请求、提示词 |
| `d5a6b7a` | 168／0／7 | 上传／删除权限与校验、非成员与 admin 检索范围、注入文档不带入无权片段、无命中不调模型、5000 两种提示且不保存、历史过滤与 10 条上限、对话隔离（HTTP 200／1404） |
| `fbf9db4` | 180／0／0 | 审计各状态、审计表与应用日志不含问题／回答／思考／资料／密钥、写入失败不影响请求、仅 admin 可查、筛选分页、无修改接口 |

- 过程中的静态检查失败：`eccd6e8` 前 Ruff 报 `tests/conftest.py` 导入块格式（I001），用 `ruff check --fix` 修正；`040a32e` 前报 `app/prompts.py` 行过长（E501），换行后通过。
- `ruff format` 在若干步骤自动重排了新文件。

## 2026-12-05 · 阶段 2 · 收尾检查（`e631272` 提交前，代码同 `fbf9db4`）

- 命令（`backend/`）：`.venv/bin/python -m ruff check --no-cache .`；同命令检查 `../scripts/server_web.py ../scripts/deploy_website.py`；`.venv/bin/python -m ruff format --no-cache --check .`；`.venv/bin/python -m pip check`；`mysqltest.sh -rfs`
- 结果：Ruff 与格式检查通过，依赖无冲突；pytest 180 通过、0 失败、0 跳过。

## 2026-12-05 · 阶段 2 · 按 docs/ai-smoke-test.md 执行冒烟步骤

- 命令：会话临时脚本提取文档中的 bash 代码块，用 `zsh -f` 执行；独立临时容器和 `127.0.0.1:8081` 的真实 HTTP 服务；第二部分用本机假模型（`127.0.0.1:8099`）代替真实模型。
- 第 1 次：中断。原因是后处理命令的正则写法错误，冒烟容器残留，已手动停止删除。
- 第 2 次：步骤 1–18 符合预期；步骤 19–21 异常，原因是验证脚本用 zsh `echo` 处理 JSON，未取到对话 id。
- 第 3 次：步骤 1–23 全部符合预期；服务端日志中无假模型的思考内容。容器与进程已清理。
- **真实模型未调用过**。

## 阶段 2 未覆盖的风险

- 未用真实模型平台验证请求格式、超时和 `reasoning_effort`。
- ngram 过于宽松：问题与资料有两个连续字符相同就会命中并调用模型。
- 历史轮次可能间接复述已无权访问的内容（见开发记录“发现但未处理”第 1 条），无测试覆盖。
- docx 无解压后大小上限。
- 上传请求体在鉴权和大小校验前已被框架完整接收，超过 1 MB 时会暂存到系统临时文件，请求结束后删除。
- pdf 提取只用 ASCII 测试文件验证过，中文 pdf 未验证。
- 审计时间字段精度为秒，`from`／`to` 边界在一秒内可能有偏差。
- 没有并发测试（同一对话同时提问由行锁和唯一约束保护，未实测）。
- 本阶段未改前端，未重跑前端检查；未在 Linux／Python 3.12 上验证新依赖。

## 2026-12-05 · 阶段 2 审查修订 · 上传请求体大小限制（`3e34af4`；运行于提交前，内容相同）

- 命令（`backend/`，占位环境变量，不需要数据库）：`.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ai_upload_limit.py`（只有测试、尚无实现）
  - 结果：0 通过、14 失败（超限与无长度请求会读取请求体；`app.upload_limit` 不存在）。其中一个用例的断言写法有误，实现时一并改正为“进入鉴权即触发假数据库异常”。
- 命令：实现后 `mysqltest.sh -rf`（全部后端测试）
  - 结果：194 通过、0 失败、0 跳过。临时容器已删除。
- 命令：`.venv/bin/python -m ruff check --no-cache .`
  - 结果：通过。
- 命令：以占位数据库配置启动 `uvicorn app.main:app --port 8082`，用 `curl` 上传 50MB 的全零假文件
  - 默认（带 `Expect: 100-continue`）：HTTP 200／1003，客户端发送 0 字节。
  - 去掉 `Expect`：HTTP 200／1003，客户端发出 883848 字节后停止。
  - 分块传输：HTTP 200／1003“上传请求必须带有 Content-Length”。
  - 服务已停止，临时文件已删除。
- 新增 14 个用例（第 6 节上传限制、第 3 节“上传须鉴权”）：超限未登录请求在读取请求体前被拒绝（ASGI 层，读取即失败；另有真实服务器只发请求头的用例）；无长度、分块、非法长度；结尾斜杠；CORS 头保留；限额内、其他方法和其他路由放行。
- 未覆盖的风险：浏览器在超限时可能显示网络错误而非 1003 提示（只用 curl 验证过），阶段 3 前端应在上传前检查大小；nginx 示例未实际运行；限额内未登录请求仍完整接收；并发上传未测试。本次未改前端，未重跑前端检查。

## 2026-12-05 · 阶段 2 审查决定落实

代码类提交前均运行全部后端测试 `mysqltest.sh -rf`（临时 MySQL 8.4.11，结束即删除）。“改动前”指只写了测试、尚未改实现时的运行；数据库用例用 `mysqltest.sh`，其余用占位环境变量直接运行 pytest。

| commit | 改动前 | 改动后（通过／失败／跳过） | 新增覆盖 |
|---|---|---|---|
| `943c4b0` | `-k history`：4 通过、2 失败 | 196／0／0 | 前一轮引用无权文档、后一轮引用公开文档并复述，后一轮不进入发给假模型的 messages，之前的轮次保留；失效轮次滑出最近 10 条后仍截断 |
| `3ca7bff` | `test_ai_documents.py` 导入失败（常量不存在） | 198／0／0 | 解压恰为 50 MB 通过、多 1 字节返回 1003；少报解压大小的文件解析失败 |
| `0ea0b16` | `test_ai_documents.py -k pdf`：3 通过、4 失败 | 203／0／0 | 默认值 500／30；页数边界；超时返回 1003 且子进程已结束；解析进程异常退出按解析失败；接口读取配置的页数上限 |
| `22fc964` | `-k "delimiters or neutralizing"`：2 失败 | 205／0／0 | 资料无法伪造或提前结束分隔段（含空格、零宽字符变体）；入库标题与用户问题不被改写 |
| `0a2397e` | `test_ai_documents.py`：33 通过、4 失败 | 215／0／0 | txt／md 的 UTF-8、带 BOM、GB18030、GBK；UTF-8 优先；两种编码都失败返回 1003。原“GB18030 文件应被拒绝”的用例按新规则替换 |

- 收尾命令（`0a2397e`，`backend/`）：`.venv/bin/python -m ruff check --no-cache .`；同命令检查 `../scripts/server_web.py ../scripts/deploy_website.py`；`.venv/bin/python -m ruff format --no-cache --check .`；`mysqltest.sh -rfs`
  - 结果：检查通过；pytest 215 通过、0 失败、0 跳过。临时容器已删除。
- `89ffbbc` 的浏览器脚本：在本机临时服务上用 `node`（v22）执行文档中的 JavaScript，**未经 ngrok，也未在真实浏览器中运行**。第 24 步 401、第 25 步 200／0、第 27 步 200／1003；第 26 步（已登录超限）得到“网络错误”，属文档列出的两种可能之一。
- `70d4f39` 只改契约文字，未运行测试。

### 本轮未覆盖的风险

- ngrok 是否保留 `Content-Length` 未验证。
- 超限上传时客户端可能只看到网络错误，阶段 3 前端须在上传前检查大小。
- pdf 解析子进程没有内存上限；并发上传会同时启动多个子进程，各自最长占用 30 秒。
- 未在安装 wheel 的部署形态、Linux 或 Windows 上验证子进程解析。
- GB18030 能解码很多非文本字节序列：部分损坏的 UTF-8 或其他单字节编码文件可能以乱码入库而不是返回 1003。
- 中和分隔标记不能防止资料用其他措辞诱导模型，提示注入仍依赖系统提示词与权限过滤。
- 历史截断每次读取整个对话的消息，超长对话的开销未测。
- 本轮未改前端，未重跑前端检查；真实模型未调用。

## 2026-12-05 · 阶段 2 审查修订三

- `22c610a`
  - 命令（实现前）：`.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_ai_documents.py -k "interpreter or two_pdfs or release"`（占位环境变量）：1 通过（独立解释器，现状即满足）、3 失败（并发上限不存在）。
  - 命令（实现并发上限后）：`mysqltest.sh -rf`：219 通过、1 失败：`test_at_most_two_pdfs_are_parsed_at_once`。
  - 原因：测试用的假解析进程正常退出但无输出，`json.loads` 异常未被转换，子线程直接抛出。修复：按解析失败处理，并增加“输出不合法”用例、收紧相关断言。
  - 重跑 `mysqltest.sh -rf` 两次：均为 221 通过、0 失败、0 跳过。
  - 新增覆盖：子进程为独立解释器且无 `preexec_fn`；两个解析进行中时第三个立即返回“服务繁忙,请稍后重试”且不启动进程，txt 不受限；崩溃、超时、输出不合法后名额释放；接口层名额占满返回 1003 且不入库（第 6 节上传校验）。
- `d13ea09`
  - 命令：`mysqltest.sh -rf`：223 通过、0 失败、0 跳过。临时容器已删除。
  - 命令：`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`：通过。
  - 新增 2 个固定现状的用例（契约 7.10）：损坏的 UTF-8 可能以乱码入库；截断期间新增的轮次不进历史，权限恢复后解除（第 3 节权限规则）。
- 未覆盖的风险：并发上限按进程计，多 worker 部署会放大；限额内的请求体在返回“服务繁忙”前仍会被完整接收；解析子进程仍无内存上限；未在 Linux、Windows 或安装 wheel 的部署形态上验证。本轮未改前端，未重跑前端检查。

## 2026-12-05 · 阶段 2 审查修订四

提交前运行全部后端测试 `mysqltest.sh -rf`（临时 MySQL 8.4.11，结束即删除）。“改动前”为只写测试时以占位环境变量运行对应用例。

| commit | 改动前 | 改动后（通过／失败／跳过） | 新增覆盖 |
|---|---|---|---|
| `4b3ed44` | `-k "inherit or allowlist"`：2 失败 | 225／0／0 | 子进程环境不含 `LLM_API_KEY`、`LLM_BASE_URL`、`DATABASE_URL`、`TEST_DATABASE_URL`、`TOKEN_SECRET` 及任意其他变量，只含白名单（允许解释器自行补充的区域设置变量） |
| `08ccc3a` | `-k "overlong or non_integer or repeated"`：8 通过、5 失败（5000 位数字、前导零补位、三种重复头；5000 位时为 `ValueError`） | 238／0／0 | 13 位、5000 位、前导零补位；负号、超长负数、小数、科学计数、正号、逗号合并、空值；重复头三种组合 |
| `a9433fa` | 行为未改，无改动前运行 | 245／0／0 | 中间件由外到内顺序；超限、超长、无长度的拒绝响应带 CORS 头；非允许来源不带；真实 uvicorn 上带 `Origin` 的超限请求；上传接口预检 |
| `c288b9a` | 文档改动，无改动前运行 | 246／0／0 | 课程服务器为单 worker，部署文档与并发常量一致 |

- 过程中的静态检查失败：`4b3ed44` 前 Ruff 报测试文件一行过长（E501，当时 225 个测试通过），改为多行字符串后重跑通过。
- 收尾命令：`.venv/bin/python -m ruff check --no-cache .`；`.venv/bin/python -m ruff format --no-cache --check .`：通过。
- 对应规则：第 3 节与第 8.2 节（密钥不外泄）、第 6 节（上传限制）。
- 未覆盖的风险：子进程最小环境未在 Linux、Windows 或安装 wheel 的部署形态上验证；子进程仍可读取同一用户可读的文件（含 `.env`）及内存无上限；CORS 行为未在真实浏览器中验证；系统层面的内存限制未配置。本轮未改前端，未重跑前端检查。

## 2026-12-05 · 阶段 3 · 前端

命令除另注明均在 `frontend/` 执行。

| 命令 | 结果 |
|---|---|
| `npm run lint`、`npm run type-check` | 各步提交前运行，无报错 |
| `npm run build` | 成功（保留原有大包提示） |
| `npm run test:admin-mock` ／ `test:ai-mock` ／ `test:ai-ui` | 收尾时 4／3／6 通过，0 失败 |
| `npx vite --port 5198 --strictPort` 后请求 `/ai` | HTTP 200 |
| `backend/`：`ruff check`、`mysqltest.sh -rf`（后端本阶段无改动） | 通过；246 通过、0 失败；临时容器已删除 |

- 新增 `test:ai-ui` 6 个用例（`614e456`）：失败时保留问题、固定提示且无全局弹窗；成功后清空并可续问、切换、删除；换账号清空状态并丢弃在途响应；空白与超长问题不发送；错误提示不含技术细节；上传前类型与大小检查（含恰好 10MB 与多 1 字节）。

### 脚本化浏览器检查（无头 Chrome，经 DevTools 协议；脚本在会话临时目录，未入库。**不是人工点检**）

- mock 模式，问答面板（`6997a4e`、`b0e2099`）：10 项通过。首次运行即全部通过，但截图发现引用标签与窄屏空状态两处显示问题，修复后重跑通过。Safari 回车修复后以模拟的 `keyCode 229` 事件重跑通过。
- mock 模式，知识库页（`bb373e4`）：首次 10 通过、1 失败——脚本读入了其他标签页中隐藏的下拉项；改为只读可见项后 11 项通过。
- mock 模式，AI 审计页（`6bfd58b`）：5 项通过；调整下拉占位文字后重跑仍通过。
- 真实后端（独立临时 `mysql:8.4.11`、`uvicorn` 8081、Vite 真实模式 5197）：
  - 未配置密钥：5 项通过（multipart 上传；超限文件无上传请求；服务端 1003 提示且保留已选文件；记录超限直传结果；“AI 功能暂未启用”且保留问题）。
  - 本机假模型：8 项通过（回答与引用只含公开资料、不含思考内容；无权资料固定回答；模型 500 时友好提示；刷新后历史仍在；admin 问答无特权；知识库管理与社团筛选；审计页无内容文本且可筛选；删除后检索不到）。
  - 服务日志中假模型思考内容、错误详情、资料文字出现次数为 0。进程与容器已清理。
- 超限直传实测：11MB、40MB 均为 `TypeError: Failed to fetch`。

### 阶段 3 未覆盖的风险

- `docs/ai-smoke-test.md` 第 6 节 28 项手工检查尚未由人执行。
- 只在 Chrome 无头模式检查；Safari、Firefox、真实中文输入法、触屏未验证。
- 未用真实模型验证回答长度、等待时间下的界面表现。
- 70 秒超时路径、后端停机时的界面、解析名额占满的提示未做浏览器检查。
- 组件没有单元测试（项目未引入组件测试依赖）；浏览器脚本不在 CI 中。

## 2026-12-05 · 冒烟测试反馈修订

命令在 `backend/`；`mysqltest.sh` 本轮改用 `127.0.0.1:3308`（3307 被冒烟测试容器占用），其余同前。代码提交前运行全部后端测试。

| commit | 改动前 | 改动后（通过／失败／跳过） | 新增覆盖 |
|---|---|---|---|
| `a1da08f` | `test_ai_llm.py` 导入失败（解析函数不存在）；`test_ai_api.py`：40 通过、8 失败 | 274／0／0 | 引用行各种写法、重复编号、部分与全部越界、超长数字、无引用行、非末行、同行尾部；只返回被引用文档且删除引用行；退回全部；无信息回答引用为空；注入内容中的引用编号不能引入其他文档；只有引用行按失败处理；**只标注公开资料时，历史校验仍覆盖读过的受限资料** |
| `c9895e6` | `-k simplified`：1 失败 | 275／0／0 | 提示词含简体中文纯文本要求 |
| `180c918` | `-k configurable`：1 失败 | 276／0／0 | 默认送入 3 个片段，设为 1、4 时随之变化 |
| `38f129f` | 新脚本，无改动前运行 | 282／0／0 | 拒绝远程、共享隧道端口和未配置；目标描述不含账号密码；按账号权限打印标题与分数、不含正文、不写文件 |

- 过程中的失败：
  - 添加引用测试的脚本第一次因断言文本已被格式化换行而未写入，当次运行的是旧测试（60 通过），修正后重做。
  - `c9895e6` 前 Ruff 报提示词一行过长（E501，当时 275 个测试通过），换行后通过。
  - `180c918` 实现后首次运行 272 通过、4 失败：权限矩阵与引用用例依赖同时检索到四份资料；在这些用例中显式设片段数为 5 后通过。
- 脚本命令行运行：独立临时库（3308）中写入三份假资料，以学生账号查询三个问题，分别命中 1 个、2 个、0 个；指向 13307 时拒绝并以状态 1 退出。容器已删除。
- 收尾：`ruff check`、`ruff format --check` 通过。本轮未改前端，未重跑前端检查。
- 未覆盖的风险：未用真实模型验证引用行与纯文本的遵守情况；引用行与正文同一行时不会被删除；`KB_MIN_SCORE` 取值尚未根据实际资料确定。
