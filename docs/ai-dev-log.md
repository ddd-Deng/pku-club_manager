# AI 使用记录（AI 知识库 + RAG 问答）

## 阶段 0 · 2026-12-05 · 只读调研与实施方案

- **任务（原话摘要）**：“为校园社团管理系统实现 AI 知识库 + RAG 问答（第一版：关键词检索）”；“阶段 0：只读代码，输出实施方案（文件清单、表结构、接口、权限函数设计、你的疑问），等我确认后再写代码”。
- **分支**：`feat/ai-kb-chat`，起点 `d7c2f17`。本阶段无 commit。
- **方案与关键决策（待确认后生效）**：
  - 权限范围集中在 `backend/app/permissions.py`，检索在 SQL `WHERE` 中过滤；检索实现放在 `retrieval.py`，保留替换接口。
  - 审计使用独立数据库会话单独提交。原因：现有 `get_db` 是单请求单事务，业务错误会回滚，复用它会丢失 `denied`／`error` 记录。放弃：在请求事务内写审计。
  - 调用模型期间不占用请求事务。放弃：沿用 `Db` 依赖包住整个问答过程。
  - 历史消息进入提示词前，按当前权限重新过滤引用过资料的回答。原因：退社或文档删除后，旧回答仍可能含有当前无权访问的内容。
- **改动文件**：仅新增本文件（未提交）。
- **调研中发现的问题**（尚未修改任何代码）：
  - 推送到 `main` 会触发 CI 发布，课程服务器部署脚本在有新迁移时备份并升级其数据库。
  - 前端请求超时为 10 秒，短于模型超时 60 秒。
  - FastAPI 处理 multipart 需要 `python-multipart`，不在任务给出的候选依赖中。
  - `tests/test_contract.py` 断言表数量为 13，新增表后需要更新。
  - 本机没有 `backend/.env.test` 与 `backend/.env.mysql`，MySQL 集成测试按现状会被跳过。
  - 部署脚本 `scripts/server_web.py` 只显式设置数据库与令牌配置，未设置任何 `LLM_*`。
- **待人工审核**：实施方案与阶段 0 提出的全部疑问。结论：审核通过
- **没做／没做完**：未写功能代码、迁移、测试；未运行任何测试，因此尚未建立 `docs/test-log.md` 条目。未读取任何 `.env` 文件内容。

## 阶段 0 补充 · 2026-12-05 · 人工答复与方案变更

- **任务（原话摘要）**：对 Q1–Q13 逐条答复，并要求把可见级别由三级改为四级，在阶段 1 方案里一并体现。
- **答复要点**：
  - Q1：`clubId` 只缩小范围；社团不存在返回 1404，其他情况不返回 403，无命中返回固定回答并审计 `no_hit`；上传／删除无权限仍返回 403。
  - Q2：admin 在问答和检索中没有特殊权限；特殊权限仅限上传／删除任意社团文档、查看知识库文档元数据列表、查看审计日志。
  - Q3：增加 `pypdf`、`python-docx`、`httpx`（转为运行依赖）、`python-multipart`，不用 openai SDK。
  - Q4：临时 `mysql:8.4` 容器，端口 3307，库 `campus_club_test`，临时密码只经环境变量传入，测试后停止并删除容器。
  - Q5–Q9、Q11：按建议。
  - Q10：不设分数阈值，增加可配置项 `KB_MIN_SCORE`（默认 0）；“ngram 过于宽松”记入测试记录的未覆盖风险。
  - Q12：按建议，但 HTTP 状态码以现有代码为准。
  - Q13：本次不启用，不改部署脚本；`LLM_API_KEY` 为空时问答返回 5000，提示“AI 功能暂未启用”。
- **方案变更：四级可见级别**：`public(1)`、`member(2)`、`officer(3)`、`manager(4)`，逐级包含。社长（`owner`）和管理该社团的 clubAdmin 为 4，`officer` 为 3，`member` 为 2，其他登录用户为 1。影响 `LEVELS`、`visibility` 的 CHECK 约束、`allowed_scope`、`chunk_filter`、上传校验、前端类型与文案、接口契约和权限测试矩阵。
- **核对 Q12 的结果**：现有代码中 1003 返回 HTTP 200；5000 返回 HTTP 503（数据库不可用）或 500（未捕获异常）；1404 多数返回 HTTP 200，管理员接口返回 404。据此，AI 服务不可用定为 HTTP 503 + 5000（阶段 0 的建议是 HTTP 200，已按现有惯例改正）。
- **待人工审核：权限相关代码**。合并到 `main` 之前须由人工审查，AI 不自行合并。结论：审核通过
- **【待确认】**：上线前需要先做每用户每日提问上限；社团管理者能否查看本社团审计（先按不能）；审计保留期（先不清理）。

## 阶段 1 · 2026-12-05 · 契约、迁移、权限函数、审计函数、测试骨架

- **任务（原话摘要）**：“契约 + 迁移 + 权限函数 + 审计函数 + 测试用例骨架”，并按阶段 0 答复和四级可见级别调整；Q5 要求契约、类型、api、mock 一并提交。
- **方案与关键决策**：
  - 权限集中在 `permissions.py`：`allowed_scope` 只依据成员记录和社长归属；检索用 `chunk_filter`。admin 的元数据列表例外单独写成 `document_list_filter`，避免例外渗入检索。放弃：在 `Scope` 里给 admin 设全局高级别。
  - `audit.record` 用独立会话提交；`club_id` 等只接受 id 形式的值。该校验挡住中文和长文本，但挡不住 36 个字符以内的字母数字串。
  - 审计表只对 `user_id` 建外键，社团或对话删除后记录保留。
  - 消息表增加 `seq` 序号列，不依赖时间排序。
  - AI 服务异常用 HTTP 503 + 5000，沿用现有“服务暂不可用”惯例。
- **契约中由 AI 补定、需确认的细节**：上传时 `visibility` 必填、无默认值；clubAdmin 传其他社团 `clubId` 返回 403；未配置密钥时即使无命中也返回 5000；返回 5000 时不保存问题和对话；对话标题取首问前 30 字；创建时未限定社团的对话续聊不得再传 `clubId`；检索关键词上限 200 字。
- **改动文件与 commit**：
  - `ae9e940`：`docs/api.md`、`frontend/` 的 `types/ai.ts`、`api/{ai,kb,audit,request}.ts`、`mock/{db,index}.ts`、`mock/handlers/{ai,misc}.ts`、`tests/ai-mock.test.mjs`、`package.json`
  - `008e08c`：`models.py`、`migrations/versions/0004_ai_knowledge.py`、`tests/test_contract.py`、`tests/test_ai_migration.py`
  - `26cbd86`：`permissions.py`、`tests/test_ai_permissions.py`
  - `97f8241`：`audit.py`、`tests/test_ai_audit.py`
  - `759f544`：`tests/test_ai_api.py`（骨架）
- **自己发现并修正的问题**：
  - 前端请求层在非 2xx 时用 HTTP 状态码覆盖业务码，503 + 5000 会变成 503；已改为保留业务码。
  - 阶段 0 建议的 AI 错误 HTTP 200 与现有惯例不符，已按代码改正。
- **环境操作**：启动并重启过一次 Docker Desktop（当时没有运行中的容器）；`mysql:8.4` 拉取失败，改用 `mysql:8.4.11`。临时容器每次测试后删除，镜像保留在本机；Docker Desktop 保持运行。
- **待人工审核：权限相关代码**（`permissions.py`、`tests/test_ai_permissions.py`、`audit.py`、契约 7.0）。合并到 `main` 之前须由人工审查，AI 不自行合并。结论：审核通过
- **【待确认】**：上线前的每用户每日提问上限；社团管理者能否查看本社团审计；审计保留期。
- **没做／没做完**：后端 AI 接口、上传解析、检索、`llm_client`、新依赖、`.env.example` 配置项（阶段 2）；界面（阶段 3）；`CLAUDE.md` 等说明文档更新（阶段 4）。未推送、未合并。

## 阶段 1 补充 · 2026-12-05 · 去除提交署名

- **任务（原话摘要）**：提交信息和 PR 描述只写前缀加中文描述，不加任何署名或会话链接行；并要求改写已有提交。
- **处理**：改写本分支 7 个未推送提交的提交信息；逐个核对说明、作者、时间和文件树一致。上文及测试记录中的 commit 哈希已换成改写后的值。

## 阶段 1 审查修订 · 2026-12-05 · permissions.py 四点修改

- **任务（原话摘要）**：“我审查了 permissions.py,核心逻辑通过。请在阶段 2 开始前先处理以下 4 点,并补测试”：有效成员统计；同社团多行成员记录取最大级别；检索关联 `KbDocument` 并排除软删除、在注释中说明可见级别复制关系；确认 `common.fail` 抛异常且 `require_club` 返回 1404。
- **逐点结论与处理**：
  1. `Member` 没有 `status`／`left_at` 等字段：移除成员删除记录，拒绝申请不生成记录。过滤逻辑无需改，在 `allowed_scope` 注释中写明，并仍通过真实接口补了“已移除成员”和“被拒绝申请人只有 public”的测试。
  2. 原实现用字典推导，后出现的行覆盖先前级别；改为取最大值。现有唯一约束 `uq_member_club_user` 使真实库不会出现重复行，因此用假会话按不同顺序测试。
  3. 原 `chunk_filter` 不检查文档删除状态；现在条件内用 `EXISTS` 关联 `KbDocument` 并要求 `deleted_at` 为空。放弃：只在阶段 2 的检索查询里写 JOIN（新增调用处容易漏掉）。可见级别过滤拆为内部函数供元数据列表复用。注释写明片段的 `visibility`／`club_id` 是复制值。
  4. `common.fail` 直接 `raise BusinessError`。`require_club` 返回 1404 原有一个依赖 MySQL 的用例，另补了不依赖数据库的用例。
- **改动文件与 commit**：`d582276`：`backend/app/permissions.py`、`backend/tests/test_ai_permissions.py`
- **自己发现并修正的问题**：无超出上述四点的新问题。
- **待人工审核**：本次对 `permissions.py` 的修改；上一条审查范围之外的 `audit.py` 与契约 7.0。结论：审核通过
- **没做／没做完**：阶段 2 未开始。阶段 2 的检索与引用查询必须使用 `chunk_filter`。

## 阶段 1 审查修订二 · 2026-12-05 · 测试补充与状态码核对

- **任务（原话摘要）**：“我审阅了 permissions.py 和 test_ai_permissions 测试,整体通过。请补充”：按社团分别计算级别的测试；同社团两行成员记录的测试；明确回答 `Member` 是否有状态字段；阶段 2 检索测试加软删除要求；核对 `require_club` 与他人对话的 1404 状态码。
- **`Member` 状态字段**：**已确认无状态字段**。模型只有 `id`、`created_at`、`club_id`、`user_id`、`role`，迁移中也没有 `status`／`left_at`。移除成员删除记录，未通过的申请不生成记录。
- **重复成员记录**：唯一约束 `uq_member_club_user` 拒绝插入，按要求断言两种插入顺序下重复插入被拒绝；`allowed_scope` 保留取最大值，并用假会话覆盖两种返回顺序。
- **状态码核对**：契约原写法不一致——社团不存在为 HTTP 200／1404，他人对话为 HTTP 404／1404。现有代码中非管理员路由的 `fail(1404)` 均返回 HTTP 200，包括访问他人通知；HTTP 404 只出现在管理员账号接口。按“以现有代码惯例为准”，他人对话改为 HTTP 200／1404，响应与对话不存在完全相同。**这改变了阶段 0 的 Q12 结论和最初任务中“返回 404”的 HTTP 层含义**。
- **阶段 2 检索测试**：在骨架中增加软删除用例，写明检索查询须关联 `KbDocument` 并要求 `deleted_at` 为空。`retrieval.py` 尚未编写，该用例目前跳过。
- **改动文件与 commit**：`9c0e7db`：`backend/tests/test_ai_permissions.py`；`bf303f3`：`docs/api.md`、`backend/tests/test_ai_api.py`。`permissions.py` 本次未改。
- **待人工审核**：状态码改动；`audit.py`。结论：审核通过
- **没做／没做完**：阶段 2 未开始。

## 阶段 2 · 2026-12-05 · 上传解析切片、检索、模型调用层、接口与审计

- **任务（原话摘要）**：“状态码改动确认……开始阶段 2”。要求按“依赖与配置 → 解析切片 → 检索 → llm_client 与提示词 → 接口 → 审计”小步提交并附测试；检索必须使用 `chunk_filter`；不读取 `reasoning_content`；pytest 不联网；审计只传 id、数字、枚举；超出契约先询问；不 push／merge／rebase。
- **改动与 commit**：

  | commit | 内容 | 文件（`backend/`） |
  |---|---|---|
  | `eccd6e8` | 依赖、配置项、禁止测试联网 | `pyproject.toml`、`requirements.lock.txt`、`.env.example`、`app/config.py`、`tests/conftest.py`、`tests/test_ai_config.py` |
  | `29a3f83` | 校验、解析、切片 | `app/documents.py`、`tests/kb_files.py`、`tests/test_ai_documents.py` |
  | `46c9cb7` | 检索 | `app/retrieval.py`、`app/permissions.py`、`tests/kb_data.py`、`tests/test_ai_retrieval.py`、`tests/test_ai_api.py` |
  | `040a32e` | 模型调用层与提示词 | `app/llm_client.py`、`app/prompts.py`、`tests/fake_llm.py`、`tests/test_ai_llm.py` |
  | `d5a6b7a` | 知识库与 AI 接口 | `app/routes/{kb,ai}.py`、`app/{main,security,schemas,serializers}.py`、`tests/test_ai_api.py`、`tests/test_ai_audit_api.py`、`tests/test_http.py` |
  | `fbf9db4` | 审计接入与查询接口 | `app/audit.py`、`app/routes/{kb,ai,admin}.py`、`app/serializers.py`、`tests/test_ai_audit_api.py`、`tests/test_http.py` |
  | `e631272` | 契约实现状态、冒烟步骤 | `docs/api.md`、`docs/ai-smoke-test.md` |

- **新增依赖及理由**：`pypdf`（提取 pdf 文字）；`python-docx`（读取 docx，连带 `lxml`）；`python-multipart`（FastAPI 接收上传所需）；`httpx`（调用模型，由开发依赖改为运行依赖）。未使用 openai SDK。
- **关键决策**：
  - 上传、删除、问答、对话删除自行管理事务：解析文件和调用模型时不持有事务；成功的审计在业务提交之后写入。
  - `chunk_filter` 的软删除子查询改用别名，使其在已关联 `KbDocument` 的查询中仍然成立；新增 `document_filter` 供标题检索和历史引用校验使用（admin 无例外）。
  - 检索接口保留可替换签名（`Retriever`）。全文无命中时对整句做转义后的 `LIKE`。
  - 越权审计中的 `clubId` 只有确实存在的社团才记录，避免写入请求中的任意字符串。
  - 文本文件只按 UTF-8 解析。放弃：回退到 GB18030（几乎能解码任意字节，会把乱码入库）。
- **审计调用点**（均只传 id、数字、枚举，`model` 取自服务端配置）：
  1. `routes/kb.py` `audited_denial`：`kb_upload`／`kb_delete` 的 `denied`
  2. `routes/kb.py` `upload_document`：`kb_upload` `ok`
  3. `routes/kb.py` `delete_document`：`kb_delete` `ok`
  4. `routes/ai.py` `chat` 未配置密钥：`chat` `error` 5000
  5. `routes/ai.py` `chat` 内部 `log`：模型失败 `error` 5000；保存时业务错误（如对话已被删除）`error`；成功 `ok`／无命中 `no_hit`
  6. `routes/ai.py` `search_knowledge`：`search` `ok`／`no_hit`
  7. `routes/ai.py` `delete_conversation`：`conversation_delete` `ok`
  - 不记审计：参数错误（1003）、不存在（1404）、未登录（401）、审计接口自身的 403。
- **自己发现并修正的问题**：问答最初用 `except Exception` 包住模型调用，会把程序缺陷伪装成服务不可用，提交前改为只捕获 `LLMError`；冒烟文档中两处写法在 zsh 下出错（可选参数不分词、行尾注释），执行前改正。
- **发现但未处理（超出现行契约，待人工决定）**：
  1. 历史过滤按契约只丢弃引用了无权文档的轮次；其后的轮次若复述过该内容且未引用该文档，仍会发给模型。建议：从第一个被丢弃的轮次起，之后的历史全部丢弃。
  2. docx 是压缩包，没有解压后大小上限；有上传权限者可用高压缩比文件占用大量内存。建议：解压总大小超过固定上限时返回 1003。
- **待人工审核：权限相关代码**。本阶段改动了 `permissions.py`，新增 `retrieval.py`、`routes/kb.py`、`routes/ai.py`、审计接入与 `security.authenticate`。合并到 `main` 之前须人工审查，AI 不自行合并。结论：审核通过
- **【待确认】**：上线前的每用户每日提问上限；社团管理者能否查看本社团审计；审计保留期。
- **没做／没做完**：界面（阶段 3）；`CLAUDE.md`、README、`ai-workflow-frontend.md` 等说明更新（阶段 4）；未用真实模型验证；未推送、未合并、未改写历史。

## 阶段 2 审查修订 · 2026-12-05 · 上传请求体大小限制

- **任务（原话摘要）**：“审阅发现一处问题:POST /api/kb/documents 在 FastAPI 解析完整个 multipart 请求之后才执行 authenticate 和权限校验,未登录或无权限的请求也能先上传超大文件”。要求请求体解析前检查 `Content-Length` 并测试；在 docs 写明反向代理上限；评估删除接口的存在性泄露并给出改法，等决定后实施。不 push。
- **回顾**：阶段 2 的测试记录把“请求体在鉴权前被完整接收”列为未覆盖风险，但没有作为待决问题提出，应当提出。
- **处理**：新增纯 ASGI 中间件 `UploadSizeLimit`，只作用于该上传接口，上限 `MAX_BYTES` 加 64KB；返回 HTTP 200／1003 并带 `Connection: close`；放在 CORS 内层，浏览器能读到提示。放弃：在路由或依赖里检查（那时请求体已解析完）；边读边计数（FastAPI 会把中途抛出的异常转成非契约的 400）——此项为依据框架行为的判断，未实际试验。
- **超出原要求的部分，需确认**：缺少合法 `Content-Length` 或带 `Transfer-Encoding` 的上传同样返回 1003。只检查 `Content-Length` 时分块传输可绕过限制。契约 7.1 已写明。
- **改动文件与 commit**：`3e34af4`：`backend/app/upload_limit.py`、`backend/app/main.py`、`backend/tests/test_ai_upload_limit.py`、`docs/api.md`；`ba5bc9c`：`docs/deployment-limits.md`
- **剩余风险**：限额内的未登录请求仍会被完整接收后才返回 401；并发与频率未限制；课程演示站点没有反向代理。

### 评估：删除接口泄露文档 id 是否存在（**未实施，等待决定**）

- **现状**：`DELETE /api/kb/documents/{id}` 对不存在或已删除的文档返回 HTTP 200／1404，对无权管理的现存文档返回 HTTP 403／403。任何登录用户拿到一个 id 即可判断它是否对应现存文档。
- **影响程度**：较低。id 为随机 UUID，无法枚举；泄露的只是“某个已知 id 仍然存在”，不含标题、社团或内容。可能知道 id 的情形：退社前见过列表、他人转发过引用。
- **建议改法**：查到文档后若调用者无管理权限，仍记 `denied` 审计（审计仅 admin 可见），但对外返回与不存在完全一致的 HTTP 200／1404“文档不存在”。在 `routes/kb.py` 中于审计之外层做转换：

  ```python
  @contextmanager
  def hidden_when_forbidden() -> Iterator[None]:
      """删除接口：无权管理与不存在对外不可区分。"""
      try:
          yield
      except BusinessError as error:
          if error.code == 403:
              fail(1404, "文档不存在")
          raise

  # delete_document 中：转换须在最外层，使 audited_denial 先看到 403 并记录
  with hidden_when_forbidden(), audited_denial(sessions, "kb_delete", who), sessions.begin() as db:
      ...
  ```

- **连带改动**：契约 7.3 与 7.0 的状态码说明；mock 的删除处理；`test_club_admin_cannot_upload_or_delete_for_another_club`、`test_denied_upload_and_delete_write_denied` 的预期；上传接口保持 403 不变。
- **与既有决定的关系**：阶段 0 的 Q1 答复为“上传/删除无权限仍返回 403”，实施本改法即修改删除部分。现有其他接口（如删除他社活动）仍返回 403。
- **备选**：对按本人级别看得到该文档的用户保留 403，仅对看不到的返回 1404。提示更友好，但多一次可见性判断。
- **待人工审核**：`upload_limit.py`；删除接口改法的决定。结论：审核通过

## 阶段 2 审查决定落实 · 2026-12-05

- **任务（原话摘要）**：确认上传大小限制与反向代理文档，冒烟测试增加经 ngrok 公网地址的浏览器上传并说明是否保留 `Content-Length`；删除接口保持现状并在契约写明理由；实施历史截断；docx 解压上限；pdf 页数与解析时间上限（写入配置并说明理由）；中和提示词分隔标记；txt／md 增加 GB18030 回退。各自单独提交，不 push／merge／rebase，阶段 3 暂不开始。
- **人工决定**：缺少合法 `Content-Length` 的上传返回 1003（上一条标为需确认）已确认；删除接口保持 403 与 1404 区分，评估中的改法不实施。
- **改动与 commit**：

  | commit | 内容 | 文件 |
  |---|---|---|
  | `89ffbbc` | ngrok 浏览器上传步骤（第 24–27 步） | `docs/ai-smoke-test.md`、`docs/deployment-limits.md` |
  | `70d4f39` | 记录删除接口决定与理由，接口未改 | `docs/api.md` |
  | `943c4b0` | 历史从第一个失效轮次起截断 | `app/routes/ai.py`、`tests/test_ai_api.py`、`docs/api.md` |
  | `3ca7bff` | docx 解压总量上限 50 MB | `app/documents.py`、`tests/{kb_files,test_ai_documents}.py`、`docs/api.md` |
  | `0ea0b16` | pdf 页数与解析时间上限 | `app/{documents,pdf_worker,config}.py`、`app/routes/kb.py`、`.env.example`、`tests/{kb_files,test_ai_api,test_ai_documents}.py`、`docs/api.md` |
  | `22fc964` | 中和分隔标记 | `app/prompts.py`、`tests/test_ai_llm.py` |
  | `0a2397e` | GB18030 回退 | `app/documents.py`、`tests/test_ai_documents.py`、`docs/api.md` |

  表中 `app/`、`tests/`、`.env.example` 均位于 `backend/`。

- **关键决策**：
  - ngrok 是否保留 `Content-Length` 无法在不对公网暴露服务的情况下确认，AI 未运行 ngrok；文档标注【由人工手动验证】。阶段 3 之前没有上传界面，步骤用浏览器控制台发起 `FormData` 上传。
  - 历史截断点按整个对话计算，再与“最近 10 条”取交集。只在窗口内判断时，失效轮次滑出后其后续轮次会重新发给模型。
  - pdf 默认上限 500 页（`KB_PDF_MAX_PAGES`）：文字上限 100 万字符，按每页约 2000 字估算。解析时间默认 30 秒（`KB_PDF_TIMEOUT_SECONDS`）：须明显短于前端 60 秒上传超时。
  - pdf 在子进程中解析，超时即终止。放弃：在页与页之间检查耗时（单页卡住时无法中断）；用线程（无法强制结束）。
  - 分隔标记采用中和：资料标题和内容中的 `【`、`】` 全部替换为 `〔`、`〕`，仅影响发给模型的文本，不改入库内容和引用标题。放弃：每次请求随机分隔符（需同时改系统提示词的规则表述）；只替换三个完整标记（带空格或零宽字符的变体可绕过）。
  - docx 按压缩包目录声明的解压大小判断，不实际解压；少报大小的文件会在解析时校验失败。上限固定为常量。
- **行为影响（供审核）**：对话中一旦有轮次引用的文档对本人不可见或被删除，之后在同一对话里新增的轮次也不会进入历史，对话实际失去上下文，需新建对话；社团删除一份公开文档同样会触发。权限恢复后历史自动恢复可用。
- **待人工审核**：以上全部改动，其中权限相关为 `943c4b0`、`22fc964`；此前列出的 `permissions.py`、`retrieval.py`、接口与审计接入。结论：审核通过
- **【待确认】**：ngrok 是否保留 `Content-Length`（手动验证）；课程服务器反向代理上限由谁配置；上线前的每用户每日提问上限；社团管理者能否查看本社团审计；审计保留期。
- **没做／没做完**：阶段 3 未开始；`CLAUDE.md`、README 等说明更新留到阶段 4；真实模型未调用；未推送、未合并、未改写历史。

## 阶段 2 审查修订三 · 2026-12-05 · pdf 解析并发与已知限制

- **任务（原话摘要）**：“6 项落实已审阅,另有两点请处理”：说明 pdf 解析子进程的启动方式，避免 Linux 下多线程 fork 死锁，增加全局并发上限（同时最多 2 个，超出返回 1003“服务繁忙,请稍后重试”）并补测试；在 docs/api.md 写明历史截断与 gb18030 两项已知限制。各自单独提交，不 push，阶段 3 暂不开始。
- **启动方式说明**：使用 `subprocess.run([sys.executable, "-m", "app.pdf_worker", ...])` 启动全新的 Python 解释器，未使用 `multiprocessing`，因此不受其 start method 影响。Linux 上 CPython 的 `subprocess` 以 fork／vfork 后立即 exec 实现，未传 `preexec_fn` 时子进程在 exec 前不执行 Python 代码。结论：启动方式无需修改，增加测试固定“独立解释器、无 `preexec_fn`、不经 shell”。该结论依据 CPython 的实现行为，**未在 Linux 上实际验证**。
- **并发上限**：模块级 `BoundedSemaphore(2)`，非阻塞获取，名额已满立即返回 HTTP 200／1003；成功、超时、异常均释放。“全局”指单个服务进程内；课程服务器以 `--workers 1` 运行（`scripts/server_web.py`），若改为多进程，总上限按进程数成倍增加。放弃：排队等待（会占住请求线程）；跨进程文件锁（现部署不需要）。
- **自己发现并修正的问题**：解析子进程退出码为 0 但输出不是合法 JSON 时会抛未处理异常（接口返回 500）；现按解析失败返回 1003。是由新写的并发测试暴露的。
- **改动文件与 commit**：`22c610a`：`backend/app/documents.py`、`backend/tests/{test_ai_documents,test_ai_api}.py`、`docs/api.md`；`d13ea09`：`docs/api.md`（新增 7.10）、两个测试文件。
- **待人工审核**：以上两个提交。结论：审核通过
- **没做／没做完**：阶段 3 未开始；未推送、未合并、未改写历史。

## 阶段 2 审查修订四 · 2026-12-05 · 子进程环境、长度头、CORS 顺序、部署说明

- **任务（原话摘要）**：“上一批已审阅。还有以下 4 项需要处理”：pdf 子进程只传最小环境变量；`Content-Length` 位数上限（超过 12 位按超限处理）并测试超长数字串、负号、小数、重复头；说明 `UploadSizeLimit` 与 `CORSMiddleware` 顺序并测试带 `Origin` 的超限请求；部署文档写明并发上限按进程计、子进程无内存上限；阶段 3 计划加入前端预检。各自单独提交，不 push／merge／rebase，阶段 3 暂不开始。
- **处理与决策**：
  1. 子进程环境改为白名单 `PATH`、`SYSTEMROOT`（Windows 启动 Python 所需）、`LD_LIBRARY_PATH`（动态链接的解释器查找自身库）。放弃：按黑名单剔除敏感变量（新增变量容易遗漏）。这不是沙箱，子进程仍以同一系统用户运行。
  2. 长度头须恰好出现一次且为非负整数；超过 12 位（含前导零）按超限处理；重复头即使取值相同也拒绝。
  3. 中间件顺序原本正确，未改行为：先添加 `UploadSizeLimit`，后添加 `CORSMiddleware`，后者在外层。补充注释、文档和测试。
  4. 部署文档增加并发与内存限制说明，并用测试固定“课程服务器单 worker、每进程上限 2”。
- **修正的既有缺陷**：超长数字串使 `int()` 抛 `ValueError`（审阅指出，测试复现）；重复的 `Content-Length` 原先只看第一个值；前导零补位的超长值原先放行。
- **改动文件与 commit**：

  | commit | 文件 |
  |---|---|
  | `4b3ed44` | `backend/app/documents.py`、`backend/tests/test_ai_documents.py` |
  | `08ccc3a` | `backend/app/upload_limit.py`、`backend/tests/test_ai_upload_limit.py`、`docs/api.md` |
  | `a9433fa` | `backend/app/main.py`（仅注释）、`backend/tests/test_ai_upload_limit.py`、`docs/deployment-limits.md` |
  | `c288b9a` | `docs/deployment-limits.md`、`backend/tests/test_ai_documents.py` |

- **待人工审核**：以上四个提交。结论：审核通过
- **没做／没做完**：阶段 3 未开始；未推送、未合并、未改写历史。

## 阶段 3 计划补充（未开始）

- 上传界面在前端先检查文件大小（≤10MB，即 10485760 字节）和扩展名（pdf、docx、md、txt，不区分大小写），不符合时直接提示、不发请求；**不依赖后端的拒绝提示**。原因：超限时服务器提前关闭连接，浏览器可能只报网络错误。后端校验保持不变。mock 与类型沿用现有契约。

## 阶段 3 · 2026-12-05 · 前端界面

- **任务（原话摘要）**：“阶段 2 审核通过,开始阶段 3:前端界面”：问答面板与全局浮窗并复用于 `/ai`；5000／503 友好提示且保留问题，问答超时大于模型超时；知识库页（中文可见级别、必选无默认、上传前前端预检、隐私提示、admin 用 `/admin/knowledge` 选社团）；admin 的 AI 审计页；mock 与真实信封一致并遵守 `CLAUDE.md`；lint／type-check／build；冒烟文档追加前端手工检查清单；更新 `CLAUDE.md`、README 等与两份记录；不 push／merge／rebase，不重启 Docker、不下载大镜像。
- **改动与 commit**（`frontend/src/` 除另注明）：

  | commit | 内容 | 主要文件 |
  |---|---|---|
  | `614e456` | 状态、预检、错误提示 | `stores/aiChat.ts`、`utils/{kbFile,constants}.ts`、`api/ai.ts`、`mock/handlers/ai.ts`、`frontend/tests/ai-ui.test.mjs`、`frontend/package.json` |
  | `6997a4e` | 问答面板、`/ai`、浮窗 | `components/ai/{AiChatPanel,AiConversationList,AiFloatingWidget}.vue`、`views/ai/AiQaView.vue`、两个布局、`components/StateBlock.vue` |
  | `bb373e4` | 知识库页 | `views/admin/{KnowledgeView.vue,AdminConsoleView.vue,components/KnowledgeBasePanel.vue}`、`router/index.ts`、`AdminLayout.vue` |
  | `6bfd58b` | AI 审计页 | `views/admin/AiAuditView.vue`、`router/index.ts`、`AdminLayout.vue` |
  | `b0e2099` | Safari 输入法回车 | `components/ai/AiChatPanel.vue` |
  | `cd2432f` | 说明文档与手工清单 | `CLAUDE.md`、三个 README、`docs/{api,ai-smoke-test,ai-workflow-frontend,backlog,admin-management}.md` |

  未新增依赖。

- **关键决策**：
  - 问答请求超时沿用 70 秒（模型超时默认 60 秒）。问答失败不走全局弹窗，由面板显示固定文案；只有契约内的“AI 功能暂未启用”及 401／403／1003／1404 的业务提示原样显示。
  - 仅在发送成功后清空输入框；发送中禁用新建、切换、删除。
  - 登录 token 变化即清空问答状态并丢弃在途响应，避免换账号后看到上一个账号的对话。
  - 回答按纯文本渲染，不使用 `v-html`。
  - 上传后清空可见级别，每次都须重新选择。
  - `StateBlock` 增加可选的 `emptyText`，默认值不变。
  - mock 增加仅用于演示的失败触发词“模拟故障”，信封与错误码同真实接口。
  - admin 的社团下拉复用 12.4 接口（支持按名称搜索）。
- **自己发现并修正的问题**：引用来源标签在切页过渡中被压缩（禁用过渡）；窄屏历史列表空状态插图被裁切；审计页下拉默认显示“请选择”；macOS Safari 输入法选词回车可能误发送。
- **实测结论**：真实后端下，浏览器绕过前端预检直接上传 11MB、40MB 文件，得到的是 `Failed to fetch`，读不到 1003 提示（Chrome 无头模式）。
- **已知限制**：
  - `/ai` 页面没有 Xmind 网页 7 的“社团文档检索框”，问答也没有限定社团的选择器（接口与 api 函数已具备）。任务清单未列出，未实现，**需决定是否补做**。
  - 历史截断（契约 7.10）在界面上没有提示。
  - 问答超过 70 秒时前端报超时，而后端可能随后仍保存该轮；重试会产生重复轮次。若把 `LLM_TIMEOUT_SECONDS` 调到 70 以上须同步调整前端。
  - 审计页只能按用户 ID、社团 ID 筛选并显示 ID，不显示名称；表格较宽需横向滚动。
  - 顶部导航与后台侧边栏在窄屏下拥挤（原有布局，本次未改）。
  - CI 只运行 `test:admin-mock`，不运行新增的 `test:ai-mock`、`test:ai-ui`（未改工作流）。
- **待人工审核**：阶段 3 全部提交；`docs/ai-smoke-test.md` 第 6 节手工清单尚未由人执行。结论：审核通过
- **【待确认】**：文档检索框与社团范围选择是否补做；ngrok 是否保留 `Content-Length`；课程服务器反向代理由谁配置；每用户每日提问上限；社团管理者能否查看本社团审计；审计保留期。
- **没做／没做完**：真实模型未调用；人工点检未进行；未推送、未合并、未改写历史。

## 冒烟测试反馈修订 · 2026-12-05 · 引用来源、纯文本回答、片段数

- **任务（原话摘要）**：“冒烟测试发现以下问题,请处理”：模型在回答末尾输出“引用:[编号]”，后端解析并删除，`references` 只含被引用文档，解析不到退回全部，无信息回答时为空，删除原“列出引用的资料标题”规则；要求简体中文纯文本；送入片段数从 5 降为 3 且可配置；写仅本机使用的相关度调试脚本。各自单独提交，不 push／merge／rebase。
- **关键决策**：
  - 只解析**最后一行**，且整行须为引用格式；兼容全角与几种方括号、逗号分隔和“无”。正文中间的类似文字、同一行尾部的引用不处理。编号越界忽略，全部无效视为解析不到。
  - **历史权限校验范围与界面引用分开**：库中 `ai_messages.references` 保存全部送入模型的文档并用 `cited` 标记，对外只返回被引用部分；历史截断按全部送入过的文档判断。原因：若只存被引用文档，模型读了受限资料却只标注公开资料（或被注入内容诱导）时，失去权限后该回答会重新进入提示词。无需迁移；旧记录没有 `cited` 字段，视为已引用。放弃：只存被引用文档。
  - 去掉引用行后回答为空，按模型返回为空处理（503／5000，不保存）。
  - 审计的 `refDocIds` 含义不变（检索到并送入的文档）。
  - 调试脚本只读、不写文件、不打印正文和连接信息；只接受本机数据库并拒绝共享库隧道端口 13307／14307；按所给账号的权限检索。
- **改动与 commit**：

  | commit | 内容 | 文件 |
  |---|---|---|
  | `a1da08f` | 引用行解析与引用范围 | `backend/app/{prompts,serializers}.py`、`app/routes/ai.py`、`tests/{test_ai_llm,test_ai_api}.py`、`docs/api.md` |
  | `c9895e6` | 简体中文纯文本 | `backend/app/prompts.py`、`tests/test_ai_llm.py` |
  | `180c918` | 片段数默认 3、`KB_TOP_K` | `backend/app/{config,retrieval}.py`、`app/routes/ai.py`、`.env.example`、`tests/test_ai_api.py`、`docs/api.md` |
  | `38f129f` | 相关度调试脚本 | `backend/scripts/kb_scores.py`、`tests/test_kb_scores.py`、`backend/README.md` |

- **环境**：本机 3307 端口被用户的冒烟测试容器占用，未触碰；测试容器改用 3308。
- **已知限制**：模型是否遵守引用与纯文本格式未用真实模型验证；不遵守时会列出全部检索结果、或在正文中留下引用文字。历史截断可能因界面上未显示的文档触发。`KB_MIN_SCORE` 仍为 0，需用脚本按实际资料确定。分数随知识库内容变化。
- **未处理**：此前提出的“文件查看与下载”方案（D1–D8）尚未得到确认，未实施。
- **待人工审核**：以上四个提交，其中权限相关为 `a1da08f`。结论：审核通过

## 阶段 4 · 2026-12-06 · 最终验证与合并前说明

- **任务（原话摘要）**：阶段 4：“全部测试、lint、type-check，并更新 `docs/ai-workflow-frontend.md`、`CLAUDE.md` 中与 AI 相关的说明”；合并到 main 之前写明“待人工审核：权限相关代码”，由用户组织人工审查，不自行合并。
- **说明文档**：`CLAUDE.md`、`frontend/README.md`、`backend/README.md`、`docs/ai-workflow-frontend.md` 等已在 `cd2432f` 更新，之后的提交又补充了部分内容（`38f129f` 等）。本阶段未再改动。
- **本次实际运行的验证**（在 `82bb54b` 之上，工作区无未提交改动）：

  | 命令 | 结果 |
  |---|---|
  | `npm run lint`（frontend） | 零报错 |
  | `npm run type-check` | 零报错 |
  | `npm run build` | 通过（有 chunk 体积提示，非错误） |
  | `npm run test:admin-mock` / `test:ai-mock` / `test:ai-ui` | 4／3／6 项全部通过 |
  | `ruff check .`（backend） | 通过 |
  | `pytest`（临时 mysql:8.4.11，端口 3308，库 `campus_club_test`） | 282 项通过，1 条 httpx 弃用警告 |

  测试容器用完已删除；用户的冒烟容器（3307）未触碰；未读取 `.env`。
- **本次未重做**：`npm run dev` 启动检查与页面手工点检未重跑，页面点检以用户填写的 `docs/ai-smoke-test.md` F1–F28（均为“通过”）为准；真实模型问答由用户在本机验证。
- **未完成或未确认**：
  - 经 ngrok 上传（`docs/ai-smoke-test.md` 第 24–27 步）无结果，反向代理是否保留 `Content-Length` 未确认。
  - `KB_MIN_SCORE` 仍为默认 0，未按实际资料确定。
  - 每用户每日提问上限未实现（用户要求启用 AI 前必须先做）；线上未配置 `LLM_*`，问答显示“AI 功能暂未启用”。
  - 系统管理员删除权限（保持／仅删除／仅查看）与文件查看下载功能（D1–D8）等待用户决定，未实施。
  - 管理者查看审计、审计保留期、反向代理由谁配置：待确认。
  - CI 未运行 `test:ai-mock`、`test:ai-ui`。
- **合并前须知**：
  - 迁移 `0004_ai_knowledge` 新建 5 张表；合并到 main 会触发 CI 发布，课程服务器会迁移共享库。按 `CLAUDE.md`，共享库升级应由维护者先备份再用迁移账号执行。
  - 分支比 `origin/main` 多 57 个提交（含本条）；执行时 `origin/main` 没有新提交，合并前需再次 fetch。
  - 2026-12-06 用户在合并前手动备份了共享库，报告的备份文件为 `/mnt/data/group7/campus-club-backups/campus_club_20261206T054328832631Z.sql.gz.enc`。备份由用户在服务器上执行，Claude 未连接服务器，未核对文件是否存在，也未做 `restore-test`；共享开发库与课程网站使用同一个数据库（见 README），因此不需要手动迁移：推送到 `main` 后由课程服务器的部署脚本先创建加密备份，再用服务器上的迁移账号把共享库升级到 `0004`（5 张新表，不修改已有表）。迁移中断时发布会暂停，需维护者检查服务器上的 `~/campus-club-web/migration-in-progress`。组员在升级后拉取代码、重装依赖并重启后端即可。
  - 未 push、未 merge、未 rebase。
- **发布与共享库升级（2026-12-06）**：
  - 第一次推送（`e97c7e6`）的 CI 在后端 ruff 步骤失败（审计接口 `from`／`to` 参数的 B008；CI 非可编辑安装生成 `build/lib`，路径忽略规则不匹配），未发布，共享库未变。已在本机用 `build/lib` 副本复现，改为 `Annotated` 写法（`145369d`），后端 pytest 282 项通过。此前本机“ruff 通过”未覆盖 CI 的 `build/lib` 路径。
  - 第二次推送（`404975c`）CI 的 test 与 publish 全部通过；线上 `version.json` 于约 14:22 变为 `404975c`。
  - 用户在服务器执行 `counts`：新增 `ai_audit_logs`、`ai_conversations`、`ai_messages`、`kb_chunks`、`kb_documents` 五张表，记录均为 0；原有表记录数与 2026-11-18 升级记录一致（users 7、student_identities 10、clubs 8、activities 12、members 4、applications 5、registrations 1、notifications 15、venues 2），`venue_reservations` 由 0 变为 1（升级后使用产生，来源未核实）；`alembic_version` 有 1 行。`counts` 只统计行数，`alembic current` 是否为 `0004` 未直接核对，由迁移在发布前执行且发布已切换推断。
  - 线上页面检查（登录、AI 页显示“AI 功能暂未启用”、知识库上传）尚未记录结果，待用户检查。
- **待人工审核：权限相关代码**。范围：`backend/app/permissions.py`（`allowed_scope`、`chunk_filter`、`document_filter`、`document_list_filter`、`require_club`）、`backend/app/routes/ai.py`（检索与历史截断）、`backend/app/routes/kb.py`（上传、删除、列表）、`backend/app/serializers.py`（`public_references`）、`backend/tests/test_ai_permissions.py`。结论：审核通过

## 平台数据 · 2026-12-06 · 让问答回答“网站本身”的问题

- **任务（原话摘要）**：让 AI 问答能回答社团有哪些、近期活动、公告、网站怎么用，不再只依赖知识库文档；从最新 `main` 开分支 `feat/ai-platform-data`。阶段 0 方案经人工审核后，决定 D1=A（只取匿名可见的活动，草稿和已下架对任何人都不可见，包括社长和 admin）；D2 抽共享过滤函数并改 3 个活动路由，放在第一个提交且零行为变化；D3 同意六种来源类型；D4 招新纳入；D5 不放场地；D6 不做迁移，`hit_count` 含义变化写入 `docs/api.md` 和审计页列名；D7 放社团成员人数；D8 以 `end_time` 为准，提示词中的时间转北京时间，测试冻结时间。另有六点修改：网站说明只用各节自己的关键词触发；做成 `site_guide.py`；社团触发词补分类名和标签；历史校验中社团不存在视为失效；知识库标题换行修复单独提交；grep `v-html` 只汇报。不 push／merge／rebase，本地 `main` 上未推送的 `f236018` 保持原样。
- **改动与 commit**（分支基于本地 `main`，含 `f236018`）：

  | commit | 内容 |
  |---|---|
  | `c84c438` | 抽取活动可见性共享过滤函数（`platform_data.py`），改 `routes/activities.py` 的列表、近期、详情三处；新增 9 条既有行为测试（社长看本社团草稿、admin 看全部草稿、学生 403、匿名 401、已删除 1404 等），**先在旧代码上跑通再重构**；原有测试一条未改 |
  | `a2700c8` | 资料标题与正文中的换行不能伪造来源头部（`prompts.single_line`／`block`），含知识库文档；新测试在旧代码上失败，修复后通过 |
  | `aedceed` | 平台数据来源（社团、活动、公告、招新）、提示词、问答流程、历史校验、审计计数；`test_ai_api.py`、`test_ai_audit_api.py` 各加一个自动夹具关闭平台数据（这两个文件验证知识库路径，其默认问题含“社团”） |
  | `94b1146` | `references` 增加来源类型；`docs/api.md` 7.0／7.4／7.7／7.9；前端类型、标签前缀、跳转、mock、审计页列名“送入来源数” |
  | `d950d67` | `site_guide.py` 与触发规则、`test_site_guide.py`、mock 与契约补充；**并入一处 `aedceed` 的遗漏修复**：只命中平台来源时审计状态误记为 `no_hit`（`routes/ai.py` 结尾仍按“有知识库片段”判断），已改为有任一来源即 `ok` |
  | 本记录的提交 | `CLAUDE.md`、README、`ai-workflow-frontend.md`、本日志与 `test-log.md` |

- **关键决策与实现要点**：
  - `collect()` 不接收用户，结构上保证任何角色结果相同；有测试断言其签名没有 `user`。
  - 活动的“近期”指 `end_time` 尚未到的已发布活动，“往期”指已结束的；状态字段滞后的活动（已过结束时间但仍为 `published`）按已结束处理，有冻结时间的测试覆盖。
  - 触发规则：社团名／标签（≥2 字）／四个分类名／“社团”；活动词或活动标题（只因标题命中时只带该活动）；“公告、通知”；“招新、招募、纳新”；网站说明各节自己的关键词。点名社团或带 `clubId` 时，活动、公告、招新只取这些社团的。
  - 限额：社团 5、活动 5、公告 5、招新 3、说明 2 节；简介 200／300 字、活动简介 200 字、公告与招新 300 字、说明每节 ≤800 字；平台来源合计 4000 字，网站说明排在最前，超出时丢弃排在后面的。
  - 对话历史：曾送入模型的活动已下架或删除、社团不存在、公告或招新已不存在、说明小节已不存在，该轮及之后全部轮次不再送入模型（与文档规则一致）。
  - 审计：不加迁移；`hit_count` 为送入模型的来源总数，`ref_doc_ids` 仍只含文档 id，平台来源的 id 与标题不入审计。
  - 引用外形：文档保留 `docId` 并加 `type`、`id`；平台来源为 `type`、`id`、`title`、可选 `clubId`；旧记录无 `type` 视为文档。前端标签形如“活动｜标题”，社团／活动跳转各自详情页，公告与招新跳转所属社团，文档与网站说明不跳转。
- **验证（均为本次实际运行，工作区无未提交改动时）**：

  | 命令 | 结果 |
  |---|---|
  | `ruff check .`（backend） | 通过；另在 `build/lib` 副本上复现 CI 路径，通过 |
  | `pytest`（临时 mysql:8.4.11，端口 3308） | 330 项通过，1 条 httpx 弃用警告 |
  | `npm run lint`／`type-check`／`build` | 退出码 0／0，构建通过 |
  | `test:admin-mock`／`test:ai-mock`／`test:ai-ui` | 4／4／7 项全部通过 |
  | 无头 Chrome（mock 模式，Vite 端口 5199，已关闭） | 提问后标签显示“文档｜”“社团｜”“活动｜”前缀；点击活动标签进 `/activities/…`、社团标签进 `/clubs/…`，文档标签不跳转；可跳转标签光标为 pointer；控制台无错误或警告 |

  未做：真实模型下的回答质量（关键词规则对表述的覆盖、模型是否遵守引用格式）、真实共享库上的页面检查、手工点检清单中与本次相关的新项。
- **`v-html` 检查**：在 `frontend/`（排除 `node_modules` 与 `dist`）对 `.vue`、`.ts`、`.html`、`.mjs`、`.js` 搜索，**没有任何匹配**；`src` 中也没有 `innerHTML`。未修改任何文件。
- **偏离与注意**：
  - “消息”页面（`/notifications`）目前是占位页（`PagePlaceholder`），顶部只有铃铛的未读数；说明里如实写成“占位页面”，没有写通知列表或“标记已读”。按用户指示，消息页面先不做。
  - 中间提交 `aedceed` 的 `public_references` 暂时只返回文档，平台来源的对外格式在 `94b1146` 才加入；按 `CLAUDE.md`“契约与前端同一次提交”的规则，契约文档与前端放在 `94b1146`。
  - 触发规则按已批准的方案：含“社团”二字的问题（如“怎么加入社团”）会同时带入至多 5 个社团的信息，这是规则本身的结果。
  - 说明小节的关键词里“AI”区分大小写，小写 `ai` 不触发（避免 email 之类误触发）。
- **网站使用说明中的数字与规则及其代码出处**（供核对；行号为本次提交时）：

  | 说明中的内容 | 代码出处 |
  |---|---|
  | 注册需学号、姓名、邮箱，且与学籍一致，否则不能注册 | `routes/auth.py:42-49`（`fail(1002, "学籍信息不匹配")`） |
  | 学号或邮箱已注册过不能重复注册 | `routes/auth.py:55` |
  | 密码至少 6 位（注册、个人中心改密码） | `schemas.py:14`（`Password` min_length=6）；`ProfileView.vue:361` |
  | 登录账号可填学号或邮箱 | `routes/auth.py:26` |
  | 登录页有“记住登录状态” | `LoginView.vue:135`；`schemas.py:52` |
  | 被管理员禁用后无法登录 | `routes/auth.py:34`（1006）；界面用词“禁用”见 `AccountsView.vue:86` |
  | 首页有社团推荐、近期活动 | `HomeView.vue:69,76` |
  | 社团广场四个分类 | `routes/clubs.py:26`（`CATEGORIES`）；`ClubPlazaView.vue:63` |
  | 按名称或关键词搜索、分页 | `ClubPlazaView.vue:69,83`；`routes/clubs.py:82`（`list_clubs` 的 keyword） |
  | 社团详情有简介、社团公告、近期活动 | `ClubDetailView.vue:137,144,156`；`routes/clubs.py:64`（近期活动取 3 个已发布） |
  | 不登录可浏览 | `router/index.ts` 中首页、`clubs`、`clubs/:id`、`activities/:id` 无 `requiresAuth`；后端 `OptionalUser` |
  | 按钮“申请加入”“申请审核中”“重新申请” | `ClubDetailView.vue:52-57` |
  | 申请理由不超过 200 字 | `schemas.py:118` |
  | 由该社团社长审核 | `routes/clubs.py:201-203`（`review` 经 `managed_club`） |
  | 已是成员、已有待审核申请不能重复；社长不能申请自己管理的社团 | `routes/clubs.py:151,159,149` |
  | 系统管理员不能申请入社、不能报名 | `security.py:91`（`student_user`） |
  | 个人中心“我的入社申请”“我的活动报名”“活动足迹”；编辑资料可改姓名、邮箱、头像；修改密码需原密码、新密码、确认 | `ProfileView.vue:233,275,301`；`:217,331-337`；`:358-364` |
  | “立即报名”“取消报名” | `ActivityDetailView.vue:38,42` |
  | 仅已发布且未开始可报名；已报名、名额满不能再报；开始后不能取消 | `routes/activities.py:199,201,208,210,224` |
  | 通知：入社结果、新活动提醒（社团成员）、场地审批反馈、社长收到新申请提醒 | `routes/clubs.py:224,167`；`routes/activities.py:164`；`routes/venues.py:163` |
  | 铃铛显示未读数；“消息”页是占位页 | `FrontLayout.vue:33,91`；`NotificationView.vue`（仅 `PagePlaceholder`） |
  | 社长后台六个分区 | `AdminConsoleView.vue:37-54` |
  | 新建活动为草稿；开始时间须晚于当前；名额须大于 0 | `routes/activities.py:123`；`schemas.py:160` |
  | 发布后学生可见；已发布可下架；只有草稿可删（社长） | `routes/activities.py:157,178,187` |
  | 招新分区可通过／拒绝申请、发布招新帖；截止日期不能早于今天 | `ApplicationReviewPanel.vue:86,98`；`routes/clubs.py:271` |
  | 成员可设为“成员”或“骨干”、可移除；不能变更或移除社长 | `schemas.py:126-129`；`MemberManager.vue:103-104`；`routes/clubs.py:257` |
  | 场地预约仅社长为本社团提交；今日起 14 天；已被待审或已通过占用的时段不能再约；由系统管理员审批 | `routes/venues.py:57`；`:15`；`:98` 与 `ACTIVE_STATUSES`；`:148` |
  | 知识库支持 pdf、docx、md、txt，不超过 10 MB | `documents.py:20,21` |
  | 四个可见级别名称 | `frontend/src/utils/constants.ts:54-57` |
  | 社长上传本社团资料，系统管理员可上传任意社团 | `routes/kb.py:30-35`（`clubAdmin` 省略取本人社团；`admin` 须指定） |
  | 问题不超过 500 字 | `schemas.py:194` |
  | AI 问答页和右下角浮窗 | `router/index.ts` 的 `ai`；`AiFloatingWidget.vue:54-56` |
  | 没有相关资料时回答“资料中没有相关信息” | `prompts.py:10` |
  | 对话记录只有本人能看到 | `routes/ai.py:30`（`own_conversation`） |
  | 管理员可改学生姓名邮箱、启用或禁用；禁用使其退出登录；在任社长要先更换才能禁用 | `routes/admin.py:82,95,99,102` |
  | 一个人最多管理一个社团 | `models.py:49`（`users.club_id` 唯一）与 `User.club_id` 为单列 |
  | 管理员不能重置密码、创建或删除账号 | `routes/admin.py` 的全部路由（48、82、95、107、129、211 行）中没有此类接口 |

  其中关键数字（6 位、200 字、500 字、14 天、10 MB、扩展名、四个分类、四个可见级别名称）由 `tests/test_site_guide.py` 与代码常量对照；其余规则靠人工核对。
- **没做／没确认**：真实模型下的效果；说明小节是否覆盖了学生常问的问题；AI 页面缺 Xmind 中的“社团文档检索框”与社团范围选择（沿用此前记录）；每用户每日提问上限等此前列出的待确认项仍未处理；未 push、未 merge、未 rebase。
- **待人工审核：权限相关代码**。范围：`backend/app/platform_data.py`（`collect`、`public_activity_filter`、`visible_refs`）、`backend/app/routes/activities.py`（三处改用共享过滤函数）、`backend/app/routes/ai.py`（`usable_history` 对平台来源的校验、审计计数）、`backend/app/serializers.py`（`public_references`）、`backend/app/prompts.py`（`single_line`／`block`）、`backend/tests/test_activity_visibility.py`、`backend/tests/test_ai_platform.py`。结论：审核通过
  
## 检索改进 · 2026-12-06 · 标题进检索与追问拼接

- **任务（原话摘要）**：解决“资料明明在却答没有相关信息”的两处：①检索只搜正文，用户问“招新说明里写了什么”时标题搜不到，要让标题进检索，且权限先于标题匹配（无权文档的标题不得参与匹配或影响结果，`clubId` 只缩小，admin 无特权）；②追问“那地点呢”单独检索只有两个字，要在短追问时拼上上一轮用户问题，且只用服务端校验过的可用历史，被截断的轮次不得参与。新分支 `feat/ai-retrieval-tuning`，从 `main` 开（`feat/ai-platform-data` 此前已合并并推送，无需从它开）。不 push／merge／rebase，不读 `.env`，只用虚构数据。
- **改动与 commit**：

  | commit | 内容 |
  |---|---|
  | `97ac58a` | 标题检索：`retrieval.py` 新增 `title_terms`／`title_match`／`title_chunks`／`retrieve`；问答改用 `retrieve`；`search()` 与 `search_documents()` 不变。测试 `test_title_match.py`（24）、`test_ai_title_retrieval.py`（16） |
  | `9972db0` | 追问拼接：`routes/ai.py` 新增 `followup_query`，检索与平台数据触发都用拼接后的查询词；`KB_FOLLOWUP_MAX_CHARS`（默认 15，0 关闭）加入 `config.py` 与 `.env.example`；测试 `test_ai_followup.py`（18）。`test_ai_api.py` 的 `app_client` 关闭拼接，原因见下 |
  | 本记录的提交 | `docs/api.md` 7.4／7.5／7.10、`backend/README.md`、`CLAUDE.md`、`docs/ai-smoke-test.md` 新增 6.5（F29–F35，结果栏待人工填写）、本日志与 `test-log.md` |

- **设计（标题检索）**：
  1. **权限先于匹配**：先用 `document_filter`（SQL 层：未删除、可见级别、`clubId` 只缩小）取出可访问文档的 id 与标题（按新到旧最多 1000 份），再只在这些标题里匹配。取片段时再经 `chunk_filter` 一次。`collect`／`search` 等其他路径不受影响。
  2. **核心标题**：去掉扩展名、开头“编号+分隔符”（`02_`、`1.`；纯数字开头如 `2026年度…` 不算编号）、文件名里的可见级别词（公开、会员、成员、骨干、管理者），再拆成中文连续段／英数字连续段（因此 `招新说明v2` 的版本号后缀不影响）。
  3. **命中规则**（任一词段满足）：A. 长度 ≥2、去掉泛词后仍 ≥2、不是纯数字，且完整出现在问题里；B. 与问题有 ≥3 个字符的公共子串（泛词先替换为占位符，所以泛词不能构成公共子串，纯数字不算）。泛词表：社团、资料、说明、通知、文档、文件、内容、信息、公告、介绍。规则 A 排在 B 前，A 按词段长度、B 按公共 3 字片段数，同分新文档在前。
  4. **取片段与合并**：至多 2 个文档、每个取开头 2 个片段，与全文结果按（文档，内容）去重，标题命中在前，总数仍受 `KB_TOP_K`。
  5. **相关度**：标题命中的片段记为常量 `TITLE_SCORE = 1_000_000.0`——它不来自全文检索，不与全文相关度比较，也不受 `KB_MIN_SCORE` 限制，固定排在前面。`scripts/kb_scores.py` 仍调用 `search`，不显示标题命中。
  6. **`/documents/search` 的结论**：不需要、也没有改动。它本来就按“关键词子串”匹配标题（`KbDocument.title.contains(keyword)`）再补正文命中；问答的模糊规则是为“整句问题”设计的，用在搜索框关键词上会让结果变得难以预期。有测试固定其行为。
- **设计（追问拼接）**：`followup_query(question, history, max_chars)`：当前问题 ≤ 阈值且 `history`（`usable_history` 截断之后的服务端历史）里有用户问题时，查询词 = 最近一条上一轮用户问题 + 空格 + 当前问题，总长度 ≤200（超出时截短上一轮问题，当前问题完整）。拼接只用于检索，送入提示词的【问题】、保存的消息和审计的 `questionLength` 仍是当前问题原文；无命中仍不调用模型。请求体本来就拒绝多余字段（`extra="forbid"`），客户端无法传入历史。
  - **平台数据是否也用拼接后的查询词（我的判断：用）**：平台数据的触发是关键词规则，追问“那公告呢”“那时间呢”同样依赖上一轮的主题（社团名、“活动”等）；不拼接就会出现知识库能续、平台数据不能续的不一致。权限不受影响（平台数据与用户无关）。代价：话题切换后的短句（如“谢谢”）也可能带出上一轮的平台数据，由模型自行判断；有测试固定这一行为。
- **既有测试**：一条未改。唯一改动是 `test_ai_api.py` 的 `app_client` 把 `kb_followup_max_chars` 设为 0：该文件的多轮对话测试验证历史截断与权限，需要每一轮独立检索，拼接后检索范围变宽，夹具里的断言（如 `{'venue'}`）就变成 `{'inner','open','venue'}`；拼接本身由新文件覆盖。
- **验证（均为本次实际运行）**：

  | 命令 | 结果 |
  |---|---|
  | `ruff check .`／`ruff format --check app tests`（backend） | 通过；`build/lib` 副本上复现 CI 路径同样通过 |
  | `pytest`（临时 mysql:8.4.11，端口 3308，库 `campus_club_test`，用完已删除） | **387 通过、1 失败**；失败的是 `tests/test_site_guide.py::test_guide_does_not_describe_features_that_do_not_exist`，原因见下，不是本任务引起 |
  | 前端 | 没有改动前端文件，未运行 |

  **未验证**：真实模型下的效果（标题命中后回答是否变好、追问是否真能答出）；冒烟文档 F29–F35 待人工执行；共享库与页面。
- **工作区里不属于本任务的改动**：`backend/app/site_guide.py` 有未提交的修改（删去“消息”页占位说明和“管理员不能重置密码、创建或删除账号”两句），我没有改动也没有提交它。它使 `test_site_guide.py` 里要求“消息通知一节写明占位页面”的断言失败；该改动提交前须决定是同步改测试，还是恢复那句话。
- **没做／需要决定**：
  1. `site_guide.py` 的上述改动如何处理（见上）。
  2. 标题命中最多占 4 个片段，默认 `KB_TOP_K=3` 时会挤掉部分全文结果；是否把默认值提到 4？（我没改。）
  3. 追问拼接不判断上一轮是否有命中；若上一轮是“你好”之类，拼接无害但无益。是否需要只拼接“上一轮有来源”的问题？（我没做，保持简单。）
  4. 标题含泛词的部分不能靠公共子串命中（如“招新说明汇总”问“招新说明”仍可由规则 A 命中，但“招新说明汇总表”问“招新”不会）；泛词表是否要调整？
- **待人工审核：权限相关代码**。范围：`backend/app/retrieval.py`（`title_chunks`、`title_match`、`retrieve`）、`backend/app/routes/ai.py`（`followup_query` 及其与 `usable_history` 的衔接）、`backend/tests/test_ai_title_retrieval.py`、`backend/tests/test_ai_followup.py`。结论：审核通过

## 检索改进 · 2026-12-06 · 审核意见处理

- **任务（原话摘要）**：对上一节“标题进检索与追问拼接”的审核意见，各自单独提交、补测试、更新记录：①标题命中的片段总数不超过 `TOP_K-1`，优先取最佳命中文档的前 2 个片段，`KB_TOP_K` 默认仍为 3；②追问拼接增加条件：上一轮助手消息有来源才拼接；③标题提取时把泛词当分隔符拆开（“招新说明汇总表”得到“招新”“汇总表”），任一核心词完整出现即命中，泛词表补“简介”，保留 ≥3 字符公共子串规则；④`docs/api.md` 7.10 补充 1000 份上限、泛词表、15 字阈值、200 字符上限、`TOP_K-1` 标题片段上限。不 push／merge／rebase。
- **改动与 commit**：

  | commit | 内容 |
  |---|---|
  | `3cba9f6` | ①：`title_chunks` 增加 `limit`，`retrieve` 传入 `top_k-1`；每个文档先取满 2 个片段，名额有剩余才取下一个文档；`top_k=1` 时不取标题片段。测试：`top_k` 为 1／2／3／5 时标题片段数为 0／1／2／4，最佳命中文档的前 2 个片段在前，其后位置是全文结果 |
  | `56620ec` | ②：`usable_history` 改为 `usable_messages`（返回通过校验的消息），新增 `previous_sourced_question`：只看最后一问一答，助手消息的已保存来源为空（没有命中，或模型回答了“资料中没有相关信息”）时不拼接；`followup_query` 改为接收这条上一轮问题。测试：上一轮无来源、模型答“没有相关信息”不拼接，有来源（含仅平台来源）拼接 |
  | `3e7631f` | ③：可见级别词和泛词都当分隔符，核心词按中文段／英数字段取；规则 A（核心词完整出现）、规则 B（≥3 字符公共子串）；泛词表加“简介”。测试：“招新”命中“招新说明汇总表”，“社团”不命中“社团章程”，每个泛词（单独、叠加）都不命中 |
  | 本记录的提交 | ④：`docs/api.md` 7.10 重写；`docs/ai-smoke-test.md` 增 F36、F37；本日志与 `test-log.md` |

- **行为变化提示**：
  - 第 3 条使两个字的核心词也能命中：“例会通知”现在拆出“例会”，问“例会什么时候举行”就会带出该文档，这是按审核意见要的效果；代价是问题里恰好含这两个字的无关问句也会带出它。
  - 第 2 条使上一节“设计（追问拼接）”里“`history` 里有用户问题即拼接”的描述不再准确，以本节为准。上一节的“需要决定”中，第 2 项（`KB_TOP_K` 默认值）和第 3 项（上一轮没有来源时是否拼接）、第 4 项（泛词表）已由本次审核意见处理；`KB_TOP_K` 默认值保持 3。
  - 上一节的“已有 `site_guide.py` 未提交改动”已按你的要求提交为 `d8c64a9`，但它使 `tests/test_site_guide.py::test_guide_does_not_describe_features_that_do_not_exist` 仍然失败（该断言要求“消息通知”一节含“占位页面”），本次没有处理，见下。
- **验证（均为本次实际运行）**：

  | 命令 | 结果 |
  |---|---|
  | `ruff check .`、`ruff format --check app tests`（backend） | 通过；`build/lib` 副本上同样通过 |
  | `pytest`（临时 mysql:8.4.11，端口 3308，库 `campus_club_test`，用完已删除） | **404 通过、1 失败**；失败项即 `test_site_guide.py` 那一条，非本次改动引起 |
  | 新增或更新的测试数量 | `test_title_match.py` 36、`test_ai_title_retrieval.py` 18、`test_ai_followup.py` 21 |
  | 前端 | 没有改动前端文件，未运行 |

  未验证：真实模型下的效果；冒烟文档 F29–F37 待人工执行；共享库与页面。
- **未处理／需要决定**：
  1. `tests/test_site_guide.py` 里要求出现“占位页面”的那一行断言与 `d8c64a9` 冲突，推送前须处理，否则 CI 失败：删掉该行，或改为“不得出现‘通知列表’‘标记已读’字样”。
  2. 泛词表里不含“章程”“须知”等常见词，它们仍是核心词。
  3. 两个字的核心词会让问题里含这两个字时就带出该文档（见“行为变化提示”）。若觉得过宽，可以把核心词的最小长度提到 3，但这样“招新”“例会”这类两字词就无法命中。
- **待人工审核：权限相关代码**。范围：`backend/app/retrieval.py`（`title_terms`、`title_match`、`title_chunks`、`retrieve`）、`backend/app/routes/ai.py`（`usable_messages`、`previous_sourced_question`、`followup_query` 及它们在 `chat` 中的衔接）、`backend/tests/test_ai_title_retrieval.py`、`backend/tests/test_ai_followup.py`。结论：审核通过

## 流式输出 · 2026-12-06 · 问答增加流式输出和进度提示

- **任务（原话摘要）**：新分支 `feat/ai-streaming`（从已含平台数据与检索优化的 `main` 开出，确认 `e3cab88`）。阶段 0 方案经审核通过；决定：客户端断开审计记 `error`＋`error_code=499`；停止生成丢弃半截文字、保留输入框；新配置 `LLM_STREAM_MAX_SECONDS=120`、心跳 15 秒；拿不到 `usage` 记空值、不发 `stream_options`；引用行之后不再发 `delta`；`api.md` 放在前端那次提交；旧 `/chat` 保留；并发上限本次不做；读取 `finish_reason`（`length` 照常保存并带 `truncated:true`，非正常结束且内容为空映射为 `LLMError`）；补充：区分“检索无来源（JSON）”与“有来源但模型答没有相关信息（流式）”，`requestStream` 同时处理 HTTP 503 与 HTTP 200 的 JSON，测试覆盖“只有心跳没有文字”不提前超时。不 push／merge／rebase，不加署名行，不调用真实模型。
- **提交**：

  | commit | 内容 |
  |---|---|
  | `119c5fa` | ① 重构：`routes/ai.py` 的 `chat` 拆成 `prepare_chat`（鉴权、对话归属、社团范围、AI 是否启用、权限范围、历史、追问拼接、检索、平台数据）与 `finish_chat`（引用解析、保存、审计）；零行为变化，既有 `-k ai` 的 305 项不改直接通过 |
  | `1248b4a` | ② `llm_client.stream`：异步读取上游 SSE，只取 `delta.content`、`finish_reason`、`usage`，忽略 `reasoning_content`；错误统一为 `LLMError`，日志只记状态、耗时、异常类型；单次读取超时沿用 `LLM_TIMEOUT_SECONDS`，总时长 `LLM_STREAM_MAX_SECONDS`；`is_truncated` |
  | `f6a97cc` | ③ `POST /api/ai/chat/stream`、`stream_text.CitationHold`、`EventStreamResponse`；`FakeLLM.stream`；`test_http.py` 的接口总数 55→56 |
  | `84444b9` | ④ 前端：`utils/sse.ts`、`requestStream`、`chatStream`、`composables/useAiStream.ts`、store／面板改造、mock 流式、`docs/api.md` 7.4.1 |
  | 本记录的提交 | ⑤ 日志、测试记录、冒烟清单 6.6、README、`CLAUDE.md` |

- **与方案不同或方案没写到的地方**：
  1. **共享流程留在 `routes/ai.py`，没有另建 `chat_flow.py`。** 既有测试用 `monkeypatch.setattr("app.routes.ai.collect" / ".utcnow" / ".retrieve")` 打补丁，搬走后补丁失效，要改动既有测试，与“既有测试不变”冲突。只把与权限无关的引用行缓冲单独放进 `app/stream_text.py`。
  2. **`finish_reason` 的处理细节**：`length` 之外的非 `stop` 原因（如 `sensitive`）在内容非空时也标 `truncated:true`（方案只规定了 `length` 和“内容为空”两种情形，这是我的判断，偏保守）；上游既没有 `[DONE]` 也没有 `finish_reason` 就结束，按“流不完整”处理为 `LLMError`。
  3. **499 可行**：`ai_audit_logs.error_code` 是可空整数，没有取值约束，也不需要迁移；`api.md` 7.4.1 与 7.9 已写明“499 = 客户端中断”。审计页（`/admin/ai-audit-logs`）直接显示数字 499，没有做文字标签。
  4. **`EventStreamResponse`**：Starlette 1.8 在 ASGI spec ≥ 2.4 且发送失败（`OSError`）时不会主动关闭事件生成器，要靠事件循环的收尾钩子，时间不确定。重写 `stream_response` 在 `finally` 里关闭生成器，使审计和上游连接及时收尾。
  5. **`done` 总是带 `truncated`（布尔）**；`truncated` 不入库，只存在于刚生成的那条本地消息里。
  6. **`requestStream` 放在 `request.ts`**（唯一用 `fetch` 的地方），以保持“所有请求走 `request.ts`、token 与 401 统一处理”。
  7. **mock 流式**把整段回答拉长到约 1 秒（每 3 个字 100 ms），便于手工点“停止生成”；mock 的 `/chat/stream` 在没有来源时与后端一样直接返回 JSON。
- **验证（均为本次实际运行；环境同前：临时 mysql:8.4.11，端口 3308，库 `campus_club_test`，随机密码，用后删除；未读取 `.env`；假模型，pytest 禁止联网）**：

  | 命令 | 结果 |
  |---|---|
  | `ruff check app tests`、`ruff format --check app tests`（backend） | 通过；`build/lib` 副本上 `ruff check` 同样通过 |
  | 全量 `pytest`（临时 MySQL） | **497 通过**（1 条 httpx 弃用警告）。新增：`test_ai_llm_stream.py` 24、`test_stream_text.py` 30、`test_ai_stream.py` 38；既有测试没有改动，仅 `test_http.py` 的接口总数断言 55→56 |
  | 前端 `npm run lint`、`npm run type-check` | 退出码 0 |
  | 前端 `node --test tests/ai-stream.test.mjs tests/ai-ui.test.mjs tests/ai-mock.test.mjs tests/admin-mock.test.mjs` | **35 通过**（`ai-stream` 新增 20；既有 15 不改） |
  | `VITE_USE_MOCK=true npx vite`，请求首页与相关模块 | 均返回 200，无编译错误 |
  | 无头 Chrome 脚本（mock 模式，脚本在会话临时目录，未入库；**不是人工点检**） | 4 项通过：进度提示与逐步出字、完成后的引用、停止生成（半截文字消失、问题保留、无新消息）、停止后重发与模拟故障 |

  **变异检查**：把“出现 `引用` 起仍发增量”“客户端断开不写审计”“空闲计时不随心跳重置”分别弄坏，对应测试均失败；把 `EventStreamResponse` 换回普通 `StreamingResponse`，断开测试**仍然通过**——这个测试不能证明该重写的必要性（生成器在测试里会被很快回收），保留它是为了让收尾的时机确定。
- **过程中的失误**：①前端 `prettier --write "src/**"` 顺带改了 8 个我没动的视图文件，已用 `git checkout` 还原，只提交相关文件；②一次想读取前端 `.env.development` 的命令被拒绝执行，没有读取任何 `.env` 文件；③无头 Chrome 脚本第一版因选择器和未关闭浏览器而卡住或误报，均为脚本问题，修正后通过。
- **未验证**：真实模型的流式（`finish_reason` 取值、`usage` 是否存在、响应延迟）；真实 uvicorn 下的客户端断开（只用直接驱动 ASGI 的两种规范版本测过）；ngrok 或其他代理是否缓冲事件流；`docs/ai-smoke-test.md` 6.6 的 F38–F47 待人工执行；共享库与页面。
- **已知限制**（已写入 `docs/api.md` 7.10）：同时进行的流式连接数和每用户提问次数没有上限；上游已完整结束、正在保存时才断开的极短窗口内，回答可能已被保存，而前端已丢弃显示。
- **待人工审核：权限相关代码**。范围：`backend/app/routes/ai.py` 的 `prepare_chat`、`finish_chat`、`ChatPlan`（从原 `chat` 搬出，逻辑未变）、`chat_stream`、`chat_events`；`backend/app/stream_text.py`；`backend/app/llm_client.py` 的 `stream`。审核要点：两个接口是否确实共用 `prepare_chat`（`test_both_endpoints_use_the_same_prepare_step`）、`/chat/stream` 是否没有另一条检索或权限路径、引用行是否不会进入增量、思考内容是否不会被读取或保存。结论：审核通过
- **需要决定**：
  1. 审计页是否要把错误码 499 显示成文字（目前直接显示数字）。
  2. 是否要给流式连接设每用户并发上限或每日提问上限（本次按决定不做）。
  3. 真实模型验证后，是否发送 `stream_options`（当前不发；智谱文档里的参数名是 `chunk_include_usage`，不是 `include_usage`，未验证）。

## 社团名单 · 2026-12-06 · 问到“有哪些社团”时说全

- **起因**：问到“社团”时，平台数据最多只带 5 个社团的详细介绍（`CLUB_LIMIT`），社团多于 5 个时回答只能列出 5 个，而且是按创建时间取前 5 个，与问题无关。种子数据里有 8 个社团。
- **做法（经你确认选第二种）**：命中的社团超过 5 个时，另附一份“全部社团名单”，每个社团一行，只含名称和分类，最多列 50 个，超出注明未列出的数量；详细介绍仍只带前 5 个。命中的社团不超过 5 个、或用 `clubId` 限定了社团时没有名单。
- **提交**（分支 `feat/ai-club-directory`，从含流式的 `main`（`09c6045`）开出）：

  | commit | 内容 |
  |---|---|
  | `c86b28c` | 后端：新增来源类型 `club_list`（id 固定为 `club-directory`），`collect` 在命中社团超过上限时插入名单（紧跟网站说明、排在详细介绍之前）；`visible_refs` 认这个类型；系统提示词规则 7 增加“名单里没有详细介绍的社团不要编造”；新增 `test_ai_club_directory.py` 12 项 |
  | `92fcd21` | 前端与契约：`AiReferenceType` 增加 `club_list`，标签“社团名单”，点击跳社团广场；mock 同步（mock 的详细介绍上限是 2 个，命中多于 2 个就附名单）；`docs/api.md` 7.0、7.4 增加该类型 |
  | 本记录的提交 | 日志、测试记录、冒烟清单 6.7 |

- **设计要点**：
  1. 提示词里这类来源的类型名是“全部社团名单”，**不以“社团”开头**，这样既有测试里对 `类型：社团` 的计数和匹配不受影响。
  2. 名单与角色无关，不含成员、申请、联系方式；社团名称等是用户可编辑文本，仍经 `single_line`／`block` 处理，测试覆盖了名称里夹带来源头部和分隔符的情况。
  3. 名单只有名称和分类，**不额外查询每个社团的成员数**，避免多社团时多出一批查询。
  4. 审计 `hitCount` 把名单算作 1 个来源（名单 1 + 详细介绍 5 = 6）。
- **既有测试**：后端既有测试一项没改；前端 `ai-mock.test.mjs` 里有 1 条断言要求“有哪些社团”的平台引用全是 `club` 类型，已改为先排除 `club_list` 再断言，并新增对名单的断言——这是行为变化带来的必要调整。
- **未验证**：真实模型下回答是否真的说全社团、是否遵守“不编造”的规则（F48–F51 待人工执行）；社团数量很多（接近或超过 50 个）时的回答长度和 token 消耗未实测。
- **已知限制**：详细介绍仍只覆盖前 5 个社团（按创建时间），问到第 6 个之后的社团又没点名时，只能给名称和分类；名单最多 50 个。
- **待人工审核：权限相关代码**。范围：`backend/app/platform_data.py` 的 `_directory_source`、`collect` 中插入名单的部分、`visible_refs` 对 `club_list` 的处理。审核要点：名单只含匿名可见的公开信息、与角色无关。结论：【待人工审核，由审核人填写】

## 服务器模型配置 · 2026-12-06 · 部署重启后不丢密钥

- **起因**：线上 AI 要靠服务器环境变量里的 `LLM_*` 才能用。自动部署每次都会执行 `server_web.py restart`，新进程继承的是部署任务的环境，不是人工登录时 `export` 的那个，所以推送一次代码密钥就丢一次。我之前说“部署不受影响”是错的，已更正。
- **做法（经你选 B）**：新增服务器上的私有文件 `~/campus-club-web/llm.env`，`scripts/server_web.py` 的 `load_llm_env` 在启动网站时读取，只认 7 个 `LLM_*` 名称，权限必须 600，缺失则 AI 保持未启用，日志只记名字不记值。分支 `feat/server-llm-config`，提交 `a5800cd`（脚本与测试）和本记录的提交（README、`deployment-limits.md`、日志）。
- **验证（实际运行）**：新增 `backend/tests/test_server_web.py` 10 项（读取与引号、白名单、权限过宽被忽略、缺失或不可读、空文件、输出里没有值、应用顺序）；后端全量 `pytest` 在 Python 3.11 与 3.12 下各 519 通过；`ruff check`、`ruff format --check` 对 `server_web.py` 与新测试通过。
- **未验证**：没有在真实服务器上运行；真实服务器上的 `server_web.py` 副本是否与仓库一致、权限 600 的文件能否被守护进程读取，需要维护者复制新脚本后实测（见 `docs/deployment-limits.md`）。
- **不在本次范围**：每用户和全站的提问次数上限（方案已写，未做）；密钥轮换与审计。
- **待人工审核**：`scripts/server_web.py` 的 `load_llm_env`（涉及密钥读取与权限判断）。审核要点：只读白名单名称、权限不对即忽略、日志不含值。结论：【待人工审核，由审核人填写】

## 个人每日提问额度 · 2026-12-07

- 分支 `feature/ai-usage-limits` 从 `main` 的 `e7babcc` 建立。用户确认每个账号每天 20 次，按北京时间自然日计算，各账号额度独立。
- `4fbab62` 新增迁移 `0005` 和每日用量表。同步与流式共用同一 MySQL 原子更新，模型调用阶段占用额度后即计次。无来源、参数失败或占用前取消不扣次数。
- `f649680` 接入两种问答、429 提示与拒绝审计。没有额度时保留输入，审计只记拒绝元数据。流式生成前断开时按上游任务是否启动记录来源。
- `9905d8b` 补充配置、服务器配置白名单和验收流程。`d9c4457` 更新数据库结构测试的表总数。
- 部署按现有流程备份共享库，再升级至 `0005`。合并前人工核对扣次阶段与 `docs/ai-smoke-test.md` 6.6.1。自动化结果见 `docs/test-log.md`。

## 文档检索与问答范围 · 2026-12-07

- 分支 `feature/ai-document-search` 从团队 `main` 的 `bad740c` 建立。两项功能沿用 `docs/api.md` 第 7.4、7.4.1 和 7.5 节的接口。
- `5512d71` 在 `/ai` 增加文档检索标签页。关键词去掉首尾空白后提交，可选社团。展示接口返回的文档元数据，失败时按上一次提交的条件重试。mock 为四份预置文档提供合成正文，上传文件在 mock 中按文件名检索。
- `005bfbc` 为完整问答页和浮窗增加问答范围。首条问题带上所选 `clubId`，续聊只传 `conversationId` 并沿用已保存范围。打开历史对话时恢复其范围，新建对话或切换账号后清空范围。
- 验收步骤见 `docs/ai-smoke-test.md` 6.8–6.9，自动化结果见 `docs/test-log.md`。合并前由组员核对角色权限与对话范围，并填写人工验收结果。
- 每日提问限额仍需确认每人和全站上限，以及停止生成后如何计数。课程站的真实模型验收仍待执行。

## 查看文档正文 · 2026-12-07

- 分支 `feature/ai-document-preview` 从 `feature/ai-document-search` 的 `ed00f3f` 建立。用户确认需要在检索后阅读正文。
- `c045db1` 新增 `docs/api.md` 7.5.1 的正文接口和前端 API、mock。通过 `document_filter` 和 `chunk_filter` 校验当前权限，拼接已保存的提取文本并去掉匹配的重叠字符。权限不足、删除和未知文档返回相同错误。mock 可读预置资料以及上传的 TXT、MD。
- `4af8fba` 在检索结果增加「查看正文」。弹窗使用纯文本显示，有加载、空正文和失败重试状态。同一或另一个标签页切换账号时清空正文与检索结果，已经发出的旧请求不能恢复旧正文。
- 合并前人工审核 `backend/app/routes/ai.py` 的 `document_content` 与权限条件，并点检 `docs/ai-smoke-test.md` 6.10。自动化结果见 `docs/test-log.md`。

## 浏览可读文档 · 2026-12-07

- 分支 `feature/ai-document-browse` 基于 `feature/ai-document-preview` 的 `5fdbaad`。用户需要直接浏览文档并保留关键词检索。
- `fe3d7fb` 新增可读文档分页接口、前端 API 和 mock。列表按与检索相同的权限过滤，支持按社团缩小范围，每页默认 10 条。返回文档元数据，查看时再请求正文。
- `3d52833` 默认展示可读文档，并在检索后提供「浏览文档」按钮。更换社团时立即更新列表或按原关键词检索。保留正文入口、失败重试和会话切换时清空旧数据的行为。
- 合并前核对 `backend/app/routes/ai.py` 的 `browse_documents` 权限与 `docs/ai-smoke-test.md` 6.11。自动化结果见 `docs/test-log.md`。

## 将文档加入问答 · 2026-12-07

- 分支 `feature/ai-document-attachments` 从团队 `main` 的 `e7babcc` 建立。文档检索结果可以直接为下一条问题选择一份资料。
- `31dffa1` 在 7.4 和 7.4.1 的共享请求中加入 `documentId`。本轮知识库检索以所选文档为范围，优先取匹配片段，无命中时取文档开头的可见片段。发送时按实际对话范围重新校验文档和片段。
- `5d143ac` 让 mock 流式请求在模拟延迟前固定请求身份，并在延迟中止后停止处理。
- `67797e1` 在 `/ai` 的检索结果增加「加入问答」，选择后显示本轮的文件名，可替换或移除。成功发送后清空选择，停止生成和失败时保留问题与资料。
- 合并前人工核对 `prepare_chat`、`retrieve_document` 的权限条件，并点检 `docs/ai-smoke-test.md` 6.12。自动化结果见 `docs/test-log.md`。
