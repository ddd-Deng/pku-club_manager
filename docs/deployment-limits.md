# 部署：请求体大小限制

## 应用内的限制

`POST /api/kb/documents` 在读取请求体和鉴权之前按请求头检查（实现见 `backend/app/upload_limit.py`）：`Content-Length` 超过 10551296 字节（10MB 加 64KB），或缺少合法的 `Content-Length`、使用分块传输时，直接返回 1003 并关闭连接。

### 与 CORS 的加载顺序

`app/main.py` 先 `add_middleware(UploadSizeLimit)`，再 `add_middleware(CORSMiddleware)`。后添加者在外层，请求依次经过 `CORSMiddleware` → `UploadSizeLimit` → 路由，因此拒绝响应也带 `Access-Control-Allow-Origin`（仅对 `CORS_ORIGINS` 中的来源）。顺序调换后，跨源部署的浏览器将读不到 1003 提示，只报网络错误；`tests/test_ai_upload_limit.py` 固定了该顺序。

带 CORS 头只保证浏览器**有权读取**响应。服务器回应后会关闭连接，浏览器若仍在发送大文件，仍可能只报网络错误（尚未在真实浏览器中验证），所以前端应在上传前先检查文件大小。反向代理自己返回的 413 不经过应用，通常不带 CORS 头。

它只能兜底，不能代替反向代理：

- 只覆盖上传接口，其他接口没有应用层的请求体上限。
- 限额以内的请求即使未登录也会被完整接收（超过 1MB 时暂存到系统临时文件，请求结束后删除），随后才返回 401。
- 不限制并发数、请求频率和慢速上传。

## 对外部署时必须配置反向代理的请求体上限

经反向代理对外提供服务时，**必须**在代理层限制请求体大小。以 nginx 为例（示例未在本项目环境中实际运行过）：

```nginx
server {
    client_max_body_size 1m;          # 其他接口
    client_body_timeout  30s;         # 限制慢速上传

    location = /api/kb/documents {
        client_max_body_size 11m;     # 略大于应用上限
        proxy_pass http://127.0.0.1:18087;
    }

    location / {
        proxy_pass http://127.0.0.1:18087;
    }
}
```

- 上传接口的代理上限要不小于应用上限，使略超 10MB 的文件仍由应用返回统一结构的 1003。超过代理上限时 nginx 返回 HTTP 413 和非本项目结构的页面，前端应在上传前先检查文件大小。
- 保持 `proxy_request_buffering` 为默认的开启状态；关闭后，分块传输的请求会原样到达应用并被拒绝。代理缓冲会占用代理主机的磁盘，应结合并发和频率限制评估。

## pdf 解析的并发与内存

- **并发上限按服务进程计。** 每个进程同时最多解析 2 个 pdf（`PDF_MAX_CONCURRENT`），超出返回 1003“服务繁忙,请稍后重试”。进程之间不共享计数：多进程部署（多个 uvicorn worker 或多个实例）时，总上限随进程数成倍增加，例如 4 个 worker 最多同时 8 个解析子进程。课程服务器当前以 `--workers 1` 启动（`scripts/server_web.py`），总上限为 2。
- **pdf 解析子进程没有内存上限。** 页数上限（默认 500）和时间上限（默认 30 秒）不限制内存占用，构造过的文件仍可能在时限内占用大量内存。对外部署应在系统层面限制服务及其子进程的内存（如 cgroup 或进程管理器的限额，本项目未配置、未验证），并按“并发上限 × 进程数”估算最坏情况。
- 子进程只继承 `PATH`、`SYSTEMROOT`、`LD_LIBRARY_PATH`。这不是沙箱：子进程与服务以同一系统用户运行，仍能访问该用户可读的文件。

## ngrok 与 Content-Length

应用要求上传请求带有合法的 `Content-Length`。**ngrok 是否原样保留该请求头尚未确认，【由人工手动验证】**，步骤见 [冒烟测试第 4 节](ai-smoke-test.md)。

## 当前课程演示站点

仓库中的部署方式是 ngrok 直接转发到 uvicorn 的 `18087` 端口（`scripts/server_ngrok.sh`、`scripts/server_web.py`），**没有配置任何代理层的请求体上限**，目前只有上述应用内限制。本次未修改部署脚本。若要启用知识库上传对外服务，需要先在 ngrok 与 uvicorn 之间增加反向代理或采用等效的限制。【待确认】由谁在课程服务器上配置。

## AI 问答每日额度

默认每账号每天 20 次实际模型调用，按北京时间零点重置。普通问答和流式问答从同一 MySQL 计数，不同账号独立。计数表由迁移 `0005` 新增，部署时先按现有流程备份，再升级数据库。维护者可用 `LLM_USER_DAILY_LIMIT` 调整默认值，修改后重启后端。

## 模型配置文件 llm.env

服务器网站的模型密钥和地址放在 `~/campus-club-web/llm.env`（不在仓库里），由 `scripts/server_web.py` 的 `load_llm_env` 在守护进程启动时读取并交给网站进程。自动部署每次都会执行 `server_web.py restart`，新守护进程继承的是部署任务的环境而不是登录会话的环境，所以密钥不能只靠终端里的 `export`。

- 只接受白名单里的 `LLM_*` 名称；数据库地址和 token 密钥由脚本另行设置，文件无法覆盖。
- 文件权限不是 600（组或其他人可读）时整份忽略，日志写一行原因；缺少文件时 AI 保持“暂未启用”。
- 日志只记录读到了哪些名字，不记录值。
- 默认问答额度随应用部署生效。课程服如需从 `llm.env` 修改 `LLM_USER_DAILY_LIMIT`，服务器上的 `server_web.py` 需包含更新后的白名单。
- 修改后需要 `restart`；守护进程在后端崩溃后自动重启时沿用启动时读到的值。
- 【待确认】服务器上的 `server_web.py` 是副本，需要维护者把仓库里的新版本复制过去才会生效；复制前建议先与服务器上的版本对比。
