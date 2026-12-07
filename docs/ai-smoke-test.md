# AI 知识库与问答：手动冒烟测试

只用假账号和假资料。全程使用临时 MySQL 容器，**不连接本机 `.env` 里的数据库，也不连接共享开发库**。第 1–3 节用 `curl` 检查接口，第 6 节是前端手工检查清单。

## 0. 启动临时环境

终端 A，从仓库根目录开始（需要 Docker 运行，本机已有 `mysql:8.4.11` 镜像，`backend/.venv` 已安装依赖）。macOS 默认的 zsh 请先在两个终端各执行一次 `setopt interactivecomments`，否则行尾注释会报错。

```bash
cd backend
export MYSQL_ROOT_PASSWORD="$(openssl rand -hex 16)" MYSQL_PASSWORD="$(openssl rand -hex 16)"
docker run -d --name campus-club-ai-smoke -p 127.0.0.1:3307:3306 --tmpfs /var/lib/mysql \
  -e MYSQL_ROOT_PASSWORD -e MYSQL_PASSWORD -e MYSQL_USER=ci -e MYSQL_DATABASE=campus_club_test mysql:8.4.11
until docker exec campus-club-ai-smoke sh -c 'MYSQL_PWD="$MYSQL_PASSWORD" mysql -h127.0.0.1 -uci -e "SELECT 1" campus_club_test' >/dev/null 2>&1; do sleep 2; done
export DATABASE_URL="mysql+pymysql://ci:${MYSQL_PASSWORD}@127.0.0.1:3307/campus_club_test?charset=utf8mb4"
export TOKEN_SECRET="$(openssl rand -hex 32)"
export LLM_API_KEY=""   # 第一部分：不启用 AI；环境变量优先于 .env
case "$DATABASE_URL" in
  *@127.0.0.1:3307/campus_club_test*) .venv/bin/alembic -c alembic.ini upgrade head && .venv/bin/python -m app.seed ;;
  *) echo "停止：DATABASE_URL 不是临时库" ;;
esac
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8081
```

## 1. 准备账号和资料

终端 B：

```bash
B=http://127.0.0.1:8081
token() { curl -s $B/api/auth/login -H 'Content-Type: application/json' \
  -d "{\"account\":\"$1\",\"password\":\"123456\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["token"])'; }
S=$(token 2024001)   # 学生 林晓，开始时不是任何社团成员
O=$(token 2021002)   # 摄影社（c-1）社长 陈光影
A=$(token admin)     # 系统管理员

D=$(mktemp -d)
printf '摄影社例会通知：每周三 19:00 在活动中心 305 举行。\n' > "$D/例会通知.txt"
printf '# 器材借用办法\n借用相机需提前一天登记。\n' > "$D/器材借用.md"
printf '社长交接清单：公章存放在 B12 号柜。\n' > "$D/交接清单.txt"

up() { local extra=(); [ -n "$4" ] && extra=(-F "clubId=$4")
  curl -s -w '  [HTTP %{http_code}]\n' $B/api/kb/documents -H "Authorization: Bearer $1" -F "file=@$2" -F "visibility=$3" "${extra[@]}"; }
get() { curl -s -w '  [HTTP %{http_code}]\n' -H "Authorization: Bearer $1" "$B$2"; }
find_doc() { curl -s -G -w '  [HTTP %{http_code}]\n' -H "Authorization: Bearer $1" $B/api/ai/documents/search --data-urlencode "keyword=$2"; }
ask() { curl -s -w '  [HTTP %{http_code}]\n' -H "Authorization: Bearer $1" -H 'Content-Type: application/json' $B/api/ai/chat -d "$2"; }
```

## 2. 第一部分：不需要模型密钥

| # | 命令 | 预期 |
|---|---|---|
| 1 | `up "$O" "$D/例会通知.txt" public`<br>`up "$O" "$D/器材借用.md" member`<br>`up "$O" "$D/交接清单.txt" manager` | 三次均 HTTP 200，`code` 0，返回元数据，不含正文 |
| 2 | `up "$S" "$D/例会通知.txt" public` | HTTP 403，`code` 403 |
| 3 | `up "$O" "$D/例会通知.txt" public c-2` | HTTP 403 |
| 4 | `up "$O" "$D/例会通知.txt" secret` | HTTP 200，`code` 1003 |
| 5 | `get "$S" /api/kb/documents` | `total` 1，只有例会通知 |
| 6 | `get "$O" /api/kb/documents` 和 `get "$A" /api/kb/documents` | 均 `total` 3 |
| 7 | `find_doc "$S" 公章`<br>`find_doc "$A" 公章` | `data` 为 `[]`（admin 检索没有特权） |
| 8 | `find_doc "$O" 公章` | 返回交接清单 |
| 9 | `find_doc "$S" 器材借用` | `[]` |
| 10 | 让学生入社（见下方命令），再执行第 9 步 | 返回器材借用；`find_doc "$S" 公章` 仍为 `[]` |
| 11 | `ask "$S" '{"question":"例会什么时候举行"}'` | HTTP 503，`code` 5000，“AI 功能暂未启用” |
| 12 | `get "$S" /api/ai/conversations` | `total` 0（失败不保存） |
| 13 | `get "$S" /api/admin/ai/audit-logs` | HTTP 403 |
| 14 | `get "$A" "/api/admin/ai/audit-logs?pageSize=100"` | 有 `kb_upload` 的 `ok` 与 `denied`、`search` 的 `ok` 与 `no_hit`、`chat` 的 `error`（`errorCode` 5000，`model` null）；没有任何问题或资料文字。第 4 步的参数错误不记审计 |

第 10 步的入社命令：

```bash
APP=$(curl -s $B/api/clubs/c-1/applications -H "Authorization: Bearer $S" -H 'Content-Type: application/json' \
  -d '{"message":"冒烟测试"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["id"])')
curl -s -X PUT $B/api/clubs/c-1/applications/$APP -H "Authorization: Bearer $O" -H 'Content-Type: application/json' -d '{"action":"approve"}'
```

## 3. 第二部分：接真实模型（可选，会消耗你的额度）

问题和上面的**假资料**会发送给你配置的模型平台。在终端 A 按 `Ctrl+C` 停止服务，然后设置密钥并重启。下面的写法不会把密钥显示在屏幕或命令历史里：

```bash
printf 'LLM API key: '; read -rs LLM_API_KEY; echo; export LLM_API_KEY
export LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4 LLM_MODEL=glm-5.3-flash LLM_REASONING_EFFORT=low
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8081
```

模型的措辞每次不同，只核对要点。终端 B 沿用原来的变量。

| # | 命令 | 预期 |
|---|---|---|
| 15 | `ask "$S" '{"question":"例会什么时候举行"}'` | 回答提到周三 19:00；`references` 含例会通知；记下 `conversationId` |
| 16 | `ask "$S" '{"question":"公章放在哪里"}'` | `answer` 恰为“资料中没有相关信息”，`references` 为 `[]`（学生看不到交接清单，未调用模型） |
| 17 | `ask "$A" '{"question":"公章放在哪里"}'` | 同上 |
| 18 | `ask "$O" '{"question":"公章放在哪里"}'` | 回答提到 B12；`references` 含交接清单 |
| 19 | `ask "$S" '{"question":"例会在哪个房间","conversationId":"<第15步的id>"}'` | 回答提到 305；`conversationId` 不变 |
| 20 | `get "$A" /api/ai/conversations/<第15步的id>` | HTTP 200，`code` 1404，“对话不存在” |
| 21 | `get "$S" /api/ai/conversations/<第15步的id>` | 能看到 4 条消息，不含任何思考内容 |
| 22 | 删除例会通知：`curl -s -X DELETE $B/api/kb/documents/<id> -H "Authorization: Bearer $O"`，再执行 `find_doc "$S" 例会通知` | `[]` |
| 23 | `get "$A" "/api/admin/ai/audit-logs?action=chat"` | 有 `ok`（带 token 数和模型名）、`no_hit`（`model` null） |

说明：全文检索使用两个字符的 ngram，只要问题和某份资料有两个连续字符相同就算命中。换别的问法时，即使资料答不了也可能调用模型，这时应由模型回答“资料中没有相关信息”。

## 4. 通过 ngrok 公网地址用浏览器上传（手动）

**ngrok 是否保留 `Content-Length`：尚未确认，【由人工手动验证】。** 应用会拒绝不带 `Content-Length` 或使用分块传输的上传；如果 ngrok 改写了这个请求头，经公网地址的所有上传都会失败。第 25 步就是判断依据。

前提：本机装有 ngrok 并已登录自己的账号；终端 A 的临时服务按第 0 节启动且 `LLM_API_KEY` 为空。**隧道开启期间，任何拿到地址的人都能用公开的演示密码访问这个临时服务**：只放假资料，不要接共享库或模型密钥，测完立即在终端 C 按 `Ctrl+C`。

终端 C 执行 `ngrok http 8081`。用浏览器打开它给出的 HTTPS 地址加 `/api/test/hello`（出现 ngrok 提示页时点 **Visit Site**），应看到 `"source":"server"`。在同一页面打开开发者工具的控制台，粘贴：

```js
const login = await (await fetch('/api/auth/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ account: '2021002', password: '123456' })
})).json()
const token = login.data.token

async function up(file, signedIn = true) {
  const form = new FormData()
  form.append('file', file)
  form.append('visibility', 'public')
  try {
    const response = await fetch('/api/kb/documents', {
      method: 'POST',
      headers: signedIn ? { Authorization: `Bearer ${token}` } : {},
      body: form
    })
    console.log(response.status, await response.text())
  } catch (error) {
    console.log('网络错误', error.message)
  }
}
const small = () => new File(['摄影社公网上传测试。'], '公网测试.txt')
const huge = () => new File([new Uint8Array(11 * 1024 * 1024)], '超大.txt')
```

然后逐条执行：

| # | 控制台命令 | 预期 | 实际结果（人工填写） |
|---|---|---|---|
| 24 | `await up(small(), false)` | HTTP 401，`code` 401（请求带有长度，进入了鉴权） | |
| 25 | `await up(small())` | 200，`code` 0。**成功即说明应用收到了合法的 `Content-Length`**；若返回 1003“上传请求必须带有 Content-Length”，说明 ngrok 未保留 | |
| 26 | `await up(huge())` | 200，`code` 1003“文件不能超过 10MB”；浏览器也可能因连接被提前关闭而打印“网络错误”，请记录实际是哪一种 | |
| 27 | `await up(huge(), false)` | 同第 26 步（未登录超限请求同样不读请求体） | |

要从磁盘选真实的假文件，执行下面一行后点击页面上出现的选择框：

```js
document.body.append(Object.assign(document.createElement('input'), { type: 'file', onchange() { up(this.files[0]) } }))
```

## 5. 清理

终端 A 按 `Ctrl+C`，然后：

```bash
docker rm -f -v campus-club-ai-smoke
unset LLM_API_KEY DATABASE_URL TOKEN_SECRET MYSQL_ROOT_PASSWORD MYSQL_PASSWORD
rm -rf "$D"   # 在终端 B 执行
```

## 6. 前端手工检查清单

结果栏由检查人填写。先按第 0 节启动临时后端（端口 8081）。另开一个终端，从仓库根目录启动真实模式前端（命令会一直运行）：

```bash
cd frontend
VITE_USE_MOCK=false VITE_API_BASE_URL=http://127.0.0.1:8081 npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

再开一个终端造假文件，放在桌面便于在浏览器里选择：

```bash
F=~/Desktop/ai-smoke && mkdir -p "$F"
head -c 11534336 /dev/zero > "$F/超大.txt"
printf '摄影社例会通知：每周三 19:00 在活动中心 305 举行。\n' > "$F/例会通知.txt"
printf '社长交接清单：公章存放在 B12 号柜。\n' > "$F/交接清单.txt"
printf 'x' > "$F/程序.exe"
```

浏览器打开 `http://127.0.0.1:5173/`，开发者工具保持打开。只看界面也可直接用 mock 模式（`npm run dev`），此时回答是固定演示文字，问题含“模拟故障”可触发失败提示。检查完删除 `~/Desktop/ai-smoke`。

### 6.1 未登录

| # | 操作 | 应看到 | 结果 |
|---|---|---|---|
| F1 | 打开首页 | 没有右下角“AI 问答”按钮 | 通过 |
| F2 | 访问 `/ai`、`/admin/knowledge` | 跳到登录页 | 通过 |

### 6.2 社长 `2021002`

| # | 操作 | 应看到 | 结果 |
|---|---|---|---|
| F3 | 管理后台 → “知识库”标签 | 上传区有隐私提示“请勿上传包含学生个人敏感信息（身份证号、手机号、成绩等）的文件；资料会被切片存入数据库，提问时相关片段会发送给第三方模型服务”；文档列表或“还没有知识库文档” | 通过 |
| F4 | 只选文件，不选可见级别 | 级别框为空（无默认值），“上传”不可点，提示“请选择可见级别” | 通过 |
| F5 | 展开可见级别 | 依次为：所有登录用户、本社团成员及以上、本社团骨干及以上、仅管理者 | 通过 |
| F6 | 上传例会通知（所有登录用户）、交接清单（仅管理者） | 提示“文档已上传”，列表两条，级别显示中文；级别框清空 | 通过 |
| F7 | **经浏览器选择超过 10 MB 的 `超大.txt`（11 MB）** | 立即提示“**文件不能超过 10 MB**”（红字加弹出提示），“上传”不可点；开发者工具 Network 中**没有**对 `/api/kb/documents` 的 POST | 通过 |
| F8 | 选择 `.exe` 等其他类型（在文件框中改为显示所有文件） | 提示“仅支持 pdf、docx、md、txt 文件”，不发请求 | 通过 |
| F9 | 删除一条文档 | 先弹确认框；确认后提示“文档已删除”，列表减少 | 通过 |
| F10 | 后台侧边栏 | 没有“知识库管理”“AI 审计”菜单；直接访问 `/admin/ai-audit-logs` 被送回首页并提示无权限 | 通过 |
| F11 | 后台任意页右下角 | 有“AI 问答”按钮，问“公章放在哪里”（配置模型后）能引用交接清单 | 通过 |

### 6.3 学生 `2024001`

| # | 操作 | 应看到 | 结果 |
|---|---|---|---|
| F12 | 首页点右下角“AI 问答” | 浮窗打开，空状态提示；有“历史对话”“新建对话” | 通过 |
| F13 | 未配置密钥时提问 | 黄色提示“AI 功能暂未启用”，问题仍在输入框，历史对话不增加；没有错误码或技术信息 | 通过 |
| F14 | 中文输入法打字时按回车选词 | 只选词，不发送；Shift+回车换行 | 通过 |
| F15 | 按第 3 节配置模型后问“例会什么时候举行” | 先显示“正在生成回答”，随后回答与“引用来源：例会通知.txt”，输入框清空；回答是简体中文纯文本，没有 Markdown 符号，也看不到“引用:[1]”这类行；引用来源只列回答实际依据的资料（模型未按格式标注时会列出全部检索到的资料） | 通过 |
| F16 | 问“公章放在哪里” | “资料中没有相关信息”，无引用 | 通过 |
| F17 | 切到“社团广场”，再进 `/ai` | 浮窗与页面显示同一对话和未发送的草稿；`/ai` 页面上没有浮窗按钮 | 通过 |
| F18 | 历史对话：新建、切换、删除 | 切换后显示对应消息；删除前有确认框 | 通过 |
| F19 | 刷新页面 | 历史对话仍在 | 通过 |
| F20 | 停掉后端后，不刷新页面、点导航进入 `/ai` | 列表显示“加载失败”和“重新加载”；提问时提示“网络异常或响应超时，请稍后重试”，问题保留 | 通过 |
| F21 | 退出后用社长账号登录 | 看不到学生的任何对话或草稿 | 通过 |
| F22 | 访问 `/admin/knowledge` | 被送回首页并提示无权限 | 通过 |

### 6.4 系统管理员 `admin`

| # | 操作 | 应看到 | 结果 |
|---|---|---|---|
| F23 | 后台侧边栏 | 有“知识库管理”“AI 审计” | 通过 |
| F24 | 知识库管理，不选社团 | 列出全部社团文档元数据（含社团列），“选择文件”不可用，提示“请先选择社团” | 通过 |
| F25 | 选择任一社团 | 只列该社团文档；可上传、删除；超大文件提示同 F7 | 通过 |
| F26 | 问“公章放在哪里” | “资料中没有相关信息”（admin 问答没有特权） | 通过 |
| F27 | AI 审计 | 表格只有时间、操作、结果、各类 ID、错误码、命中数、问题字数、模型、耗时、token；**没有**任何问题、回答或资料文字；表格较宽时可横向滚动 | 通过 |
| F28 | 按结果、操作、用户 ID、时间范围筛选并翻页 | 结果随筛选变化；无匹配时“没有符合条件的记录”；“重置”恢复 | 通过 |

### 6.5 检索改进：标题命中与追问（需配置模型）

准备：社长 `2021002` 上传 `招新说明.txt`（正文只写“欢迎提交作品集”，不含“招新说明”四个字，可见级别“所有登录用户”）和 `预算表.txt`（正文“全年经费一万元”，“仅管理者”）；例会通知已按第 1 节上传。结果栏由检查人填写。

| # | 账号与操作 | 应看到 | 结果 |
|---|---|---|---|
| F29 | 学生问“招新说明里写了什么” | 回答依据“欢迎提交作品集”，引用来源含“文档｜招新说明.txt”（还可能有“招新｜…”） | 通过 |
| F30 | 学生、admin 分别问“预算表里写了什么” | “资料中没有相关信息”，无引用 | 通过 |
| F31 | 社长问“预算表里写了什么” | 回答“全年经费一万元”，引用“文档｜预算表.txt” | 通过 |
| F32 | 学生问“例会什么时候举行”，回答后在**同一对话**追问“那地点呢” | 追问能答出地点（305），引用例会通知；界面上显示的问题仍是“那地点呢” | 通过 |
| F33 | 学生**新建对话**，直接问“那地点呢” | “资料中没有相关信息”，无引用 | 通过 |
| F34 | 学生问“社团有哪些资料” | 不会因为文件名含“社团”“资料”就把一堆文档当作引用（引用里没有“文档｜…”） | 通过 |
| F35 | 学生在 F32 的同一对话里追问一个超过 15 个字的无关问题，如“我想再确认一下那个具体的位置在哪里” | 不拼接上一轮，通常回答“资料中没有相关信息” | 通过 |
| F36 | 学生新建对话，先问“你好”（无来源），再追问“那地点呢” | 不拼接上一轮，“资料中没有相关信息”，无引用 | 通过 |
| F37 | 学生问“招新什么时候开始”（已上传 `招新说明.txt`，所有登录用户可见） | 引用里含“文档｜招新说明.txt”：标题里的“招新”是核心词，“说明”只起分隔作用 | 通过 |

注：自“无资料回复改为更自然的说法”起，上表中“资料中没有相关信息”指新的固定回复“抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。”；F29–F37 的“通过”是改动前用旧语句测得的结果。

### 6.6 流式输出（需配置真实模型，会消耗额度）

准备：按第 3 节配置真实模型并启动后端和前端（`VITE_USE_MOCK=false`）。结果栏由检查人填写；没运行的项保持空白。

| # | 账号与操作 | 应看到 | 结果 |
|---|---|---|---|
| F38 | 学生问“例会什么时候举行” | 先出现“正在检索资料…”，接着“已找到 N 条相关资料，正在生成回答…”，文字逐步增多，结束后显示引用来源；按钮在生成期间是“停止生成” | 通过 |
| F39 | 同上，观察回答文字 | 过程中任何时刻都没有出现“引用:[…]”这一行；结束后回答与过程中的文字一致（可能少末尾空白） | 通过 |
| F40 | 提问后在文字出现一半时点“停止生成” | 半截文字消失，提示“已停止生成，你的问题仍保留在输入框中。”，输入框仍是原问题，对话里没有多出消息；刷新页面后该轮不存在 | 通过 |
| F41 | 点“发送”重新提问（接 F40） | 正常完成，提示消失 | 通过 |
| F42 | 管理员在 `/admin/ai-audit-logs` 查看 F40 对应记录 | 状态 error、错误码 499，token 数为空；F38 的记录为 ok，token 数是否有值请如实填写（待确认：智谱流式是否返回 usage） | 通过 |
| F43 | 问一个与资料无关的问题，如“火星基地气象” | 不出现流式过程，直接显示固定回复；对话被保存 | 通过 |
| F44 | 把 `LLM_MAX_TOKENS` 临时调到很小（如 20）重启后端，提问 | 回答被截断，气泡下显示“回答可能不完整”；刷新页面后该提示消失；测完改回原值 | 通过 |
| F45 | 清空 `LLM_API_KEY` 重启后端，提问 | 直接提示“AI 功能暂未启用”，没有进度提示；测完恢复 | 通过 |
| F46 | 通过 ngrok 公网地址重复 F38 | 文字是逐步出现还是结束时一次性出现？请如实填写（若被代理缓冲，功能仍可用） | 通过 |
| F47 | 浏览器开发者工具的网络面板看 `chat/stream` 响应 | 内容类型为 `text/event-stream`，只有 status、delta、done 事件和注释行；没有模型思考内容 | 通过 |

### 6.7 社团名单（需配置真实模型）

准备：数据库里的社团多于 5 个（种子数据有 8 个）。结果栏由检查人填写；没运行的项保持空白。

| # | 账号与操作 | 应看到 | 结果 |
|---|---|---|---|
| F48 | 学生问“学校有哪些社团” | 回答能说出全部社团的名称（不再只有 5 个）；引用来源里有“社团名单｜全部社团名单”标签，点击跳到社团广场 | |
| F49 | 接 F48，问其中第 6 个之后的某个社团“XX 社是做什么的” | 回答只说明名称和分类，不编造简介或活动；若问题点名了该社团（如“介绍一下羽毛球社”）则按详细介绍回答 | |
| F50 | 问“介绍一下辩论社” | 不出现“社团名单”标签（命中的社团不超过 5 个） | |
| F51 | 管理员和社长各问一次 F48 | 名单内容与学生完全相同，没有额外内容 | |

### 6.8 文档检索

在 mock 模式下登录后，进入“AI 问答” → “文档检索”。所用的文档均为 mock 自带的演示数据。结果栏由检查人填写。

| 步骤 | 操作 | 预期 | 结果 |
|---|---|---|---|
| F52 | 学生只输入空格，再输入“摄影社章程”并按回车 | 空白不能提交；结果显示摄影社章程、社团、上传时间与可见级别 | |
| F53 | 搜索一次后，对同一关键词分别选择摄影社、另一个社团，再清除社团筛选 | 换社团后按原关键词更新结果。摄影社有结果，另一个社团无匹配。恢复全部社团后能再次查到。点击“清空”回到可读文档列表 | |
| F54 | 学生、社长、系统管理员分别检索“社长交接” | 只有摄影社社长能查到交接清单 | |
| F55 | 在连接独立测试后端的页面阻断检索请求，提交关键词后恢复网络并点击“重新加载” | 显示失败态；恢复后按原关键词和社团范围重查 | |

### 6.9 问答范围

在 mock 模式下用学生账号登录。结果栏由检查人填写。

| 步骤 | 操作 | 预期 | 结果 |
|---|---|---|---|
| F56 | 新建对话，选择摄影社并问“例会什么时候举行” | 生成过程中及结束后范围锁定；获得回答后仍显示摄影社 | |
| F57 | 新建对话，再打开 F56 的历史对话并追问 | 新对话默认“全部社团”；打开历史恢复摄影社；追问保存到同一个对话 | |
| F58 | 在浮窗中选择摄影社并填写问题，再打开完整页面 | 页面保留浮窗中的范围和草稿；文档检索的社团筛选独立 | |
| F59 | 在新对话选定社团并发问，生成中点击“停止生成” | 首个问题和已选范围保留，可修改范围或直接重试 | |

### 6.10 查看文档正文

预置 mock 账号和资料可用于检查页面。使用配置了独立测试库的真实后端时，先按第 2 节上传演示文档。F60 使用 `例会通知.txt`，F61 使用 `交接清单.txt`。

| 步骤 | 操作 | 预期 | 结果 |
|---|---|---|---|
| F60 | 学生检索「章程」，点击 `摄影社章程.pdf` 的「查看正文」 | 弹窗显示文档名和已提取的文字。关闭后仍可使用原检索结果 | |
| F61 | 摄影社社长打开管理级别资料，随后切到学生或系统管理员访问同一正文接口 | 摄影社社长能阅读正文。学生和系统管理员收到 1404，接口消息为「文档不存在」 | |
| F62 | 在独立测试后端阻断一次正文请求，恢复网络后点「重新加载」 | 弹窗显示失败态，恢复后仍加载同一文档 | |
| F63 | 在独立测试后端由社长删除一份已检索到的演示文档，尝试从原结果打开它 | 正文加载失败并提示「文档不存在」 | |
| F64 | 在第一个标签页打开正文，再在同站的另一标签页退出或切换账号 | 第一个标签页清空结果和弹窗，提示刷新页面 | |

### 6.11 浏览可读文档

在 mock 模式下使用预置账号和资料。分页可用独立测试后端或追加合成文档的 mock 数据检查。结果栏由检查人填写。

| 步骤 | 操作 | 预期 | 结果 |
|---|---|---|---|
| F65 | 学生首次打开「文档检索」，直接点 `摄影社章程.pdf` 的「查看正文」 | 页面默认显示可读文档列表。输入框为空，仍能打开正文 | |
| F66 | 浏览时选摄影社，再换另一个社团。分别用学生、社长和系统管理员浏览摄影社 | 切换社团后立即刷新。交接清单只出现在摄影社社长的列表中 | |
| F67 | 准备 11 份及以上可读文档，打开第二页，再更换社团范围 | 每页最多 10 份。换社团后回到第一页 | |
| F68 | 搜索正文关键词「周五例会」，再点「浏览文档」 | 先显示命中的文档，随后回到当前社团范围下的可读文档列表 | |

### 6.12 将资料加入问答

页面交互可在 mock 模式检查。模型提示词和真实权限用独立测试后端与演示资料检查。结果栏由检查人填写。

| 步骤 | 操作 | 预期 | 结果 |
|---|---|---|---|
| F69 | 学生在「文档检索」对 `摄影社章程.pdf` 点「加入问答」 | 切到「问答」，输入框上方出现「本轮资料」及文件名，可继续编辑问题或移除资料 | |
| F70 | 带上该资料问「这份资料写了什么」，然后再次打开文档检索 | 生成完成后清除本轮选择。正常回答的文档引用来自所选文档 | |
| F71 | 生成中点「停止生成」，或在 mock 模式问「模拟故障」 | 已选资料与问题保留。改好问题后可以重试 | |
| F72 | 创建限定篮球社的对话，尝试从文档检索加入摄影社章程 | 页面提示文档与所选社团范围不符，可以留在当前对话或新建对话 | |
| F73 | 在独立测试后端选中文档后，移除该账号的读取权限或删除文档，再发送 | 本轮请求收到 1404，无新增历史消息。移除资料后可继续提问 | |
