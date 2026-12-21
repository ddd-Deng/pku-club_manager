# 前后端接口契约（API Contract）

> 校园社团管理系统（基础 V1.0）· 前端 ↔ 后端 / AI 服务接口约定
> 本文档是**唯一权威契约**：前端 `frontend/src/types`、`frontend/src/api`、`frontend/src/mock` 与后端实现都必须与此一致。
> 覆盖 Xmind 页面结构图中的全部功能点。变更接口请同步修改本文档与前端类型定义。
> 当前 `backend/` 已实现认证 2.1–2.3、2.5，用户 3.1–3.6，社团 4.1–4.14（含图片上传 4.13–4.14），活动 5.1–5.10，场地与物资预约 6.1–6.4，知识库与 AI 7.1–7.9（含流式问答 7.4.1、正文查看 7.5.1 和可读文档浏览 7.5.2）、通知 8.1–8.4、搜索 9.1–9.4、连通性 10.1 和管理员 12.1–12.5，共 70 个接口。密码找回仍未实现。前端 mock 覆盖范围与真实后端实现范围不同。

## 1. 通用约定

### 1.1 基础信息

| 项       | 约定                                                                                               |
| -------- | -------------------------------------------------------------------------------------------------- |
| 协议     | HTTP/HTTPS + JSON（`Content-Type: application/json; charset=utf-8`）                               |
| baseURL  | 由前端环境变量 `VITE_API_BASE_URL` 配置（默认 `http://localhost:8080`）                            |
| 路径前缀 | 所有接口以 `/api` 开头                                                                             |
| 时间格式 | ISO 8601 字符串，如 `2026-10-20T14:00:00.000Z`                                                     |
| ID 类型  | `string`（后端可用数字自增或 UUID，序列化为字符串）                                                |
| 命名风格 | JSON 字段统一 `camelCase`                                                                          |
| 鉴权方式 | 请求头 `Authorization: Bearer <token>`，token 由登录接口下发                                       |
| 跨域     | 前端与后端不同源时，后端需允许 `GET/POST/PUT/DELETE/OPTIONS` 与 `Authorization`、`Content-Type` 头 |

### 1.2 统一响应结构

所有接口（含成功与失败）都返回同一层信封：

```json
{
  "code": 0,
  "message": "ok",
  "data": {}
}
```

| 字段    | 类型   | 说明                                          |
| ------- | ------ | --------------------------------------------- |
| code    | number | `0` 表示成功；非 `0` 为业务错误码（见 1.4）   |
| message | string | 成功为 `ok`，失败为可直接展示给用户的中文提示 |
| data    | any    | 业务数据；无返回值时为 `null`                 |

> HTTP 状态码建议：业务错误也返回 200，由 `code` 表达；鉴权失败返回 401；权限不足返回 403。前端对 `code !== 0`、HTTP 401/403 均做统一处理。

### 1.3 统一分页结构

所有列表接口的 `data` 必须为：

```json
{
  "list": [],
  "total": 0,
  "page": 1,
  "pageSize": 10
}
```

| 查询参数 | 类型   | 默认 | 说明               |
| -------- | ------ | ---- | ------------------ |
| page     | number | 1    | 页码，从 1 开始    |
| pageSize | number | 10   | 每页条数，最大 100 |

> 少量明确不分页的接口（如分类枚举、首页推荐、未读数、足迹）在文档中单独标注「不分页」，直接返回数组或对象。

### 1.4 错误码

| code | 含义                                      | 前端行为                               |
| ---- | ----------------------------------------- | -------------------------------------- |
| 0    | 成功                                      | 取 `data`                              |
| 401  | 未登录 / token 失效                       | 清 token 并跳 `/login?redirect=原路径` |
| 403  | 角色或数据权限不足                        | 提示 message                           |
| 1001 | 账号或密码错误                            | 提示 message                           |
| 1006 | 账号已停用                                | 提示联系管理员，不能登录               |
| 1002 | 学籍信息不匹配（找回密码 / 身份校验失败） | 提示 message                           |
| 1003 | 请求参数不完整或非法                      | 提示 message                           |
| 1004 | 资源已存在（如学号已注册）                | 提示 message                           |
| 1005 | 原密码不正确                              | 提示 message                           |
| 1404 | 资源不存在                                | 提示 message                           |
| 1409 | 状态冲突（重复申请 / 重复报名）           | 提示 message                           |
| 1410 | 已处理，不能重复操作                      | 提示 message                           |
| 1411 | 名额已满                                  | 提示 message                           |
| 1412 | 活动未发布，不可操作                      | 提示 message                           |
| 1413 | 时段不存在                                | 提示 message                           |
| 1414 | 时段已被占用                              | 提示 message                           |
| 5000 | 服务端内部错误（AI 接口另见第 7 章）      | 提示 message                           |

### 1.5 角色

| 角色值    | 中文              | 权限范围                                                            |
| --------- | ----------------- | ------------------------------------------------------------------- |
| student   | 学生              | 浏览、报名活动、提交入社申请、个人中心                              |
| clubAdmin | 社长 / 社团管理员 | 可报名活动及申请加入其他社团；管理**本社团**的资料、活动、招新、成员。知识库与 AI 见第 7 章 |
| admin     | 系统管理员        | 全部社团管理权限 + 场地预约审批 + 全局数据                          |

### 1.6 公共枚举

```json
{
  "role": ["student", "clubAdmin", "admin"],
  "clubCategory": ["学术科技", "文化艺术", "体育竞技", "志愿服务"],
  "activityStatus": ["draft", "published", "unpublished", "finished"],
  "activityType": ["讲座", "比赛", "演出", "实践", "志愿活动"],
  "applicationStatus": ["pending", "approved", "rejected"],
  "reservationStatus": ["pending", "approved", "rejected"],
  "notificationType": ["application", "activity", "venue"],
  "memberRole": ["member", "officer", "owner"],
  "kbVisibility": ["public", "member", "officer", "manager"],
  "aiMessageRole": ["user", "assistant"],
  "aiAuditAction": ["chat", "search", "kb_upload", "kb_delete", "conversation_delete"],
  "aiAuditStatus": ["ok", "no_hit", "denied", "error"]
}
```

---

## 2. 登录注册与身份（Xmind 网页 2）

### 2.1 POST /api/auth/login — 统一账号登录

- 所需角色：公开
- 请求参数

  | 字段     | 类型    | 必填 | 说明                                  |
  | -------- | ------- | ---- | ------------------------------------- |
  | account  | string  | 是   | 学号或邮箱                            |
  | password | string  | 是   | 密码                                  |
  | remember | boolean | 否   | 是否记住登录状态（影响 token 有效期） |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "token": "eyJhbGciOiJIUzI1NiJ9.mock",
      "user": {
        "id": "u-student",
        "name": "林晓",
        "studentNo": "2024001",
        "email": "linxiao@campus.edu.cn",
        "role": "student",
        "avatar": "🧑‍🎓",
        "clubId": null,
        "clubName": null
      }
    }
  }
  ```

- 错误码：1001 账号或密码错误；1003 参数不完整

### 2.2 POST /api/auth/register — 注册学生账号

- 所需角色：公开（注册成功即返回 token，前端自动登录）
- 请求参数

  | 字段      | 类型   | 必填 | 说明                     |
  | --------- | ------ | ---- | ------------------------ |
  | name      | string | 是   | 姓名                     |
  | studentNo | string | 是   | 学号，需通过学生身份校验 |
  | email     | string | 是   | 邮箱                     |
  | password  | string | 是   | 密码，至少 6 位          |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "token": "eyJhbGciOiJIUzI1NiJ9.mock",
      "user": {
        "id": "u-2024099",
        "name": "张三",
        "studentNo": "2024099",
        "email": "zhangsan@campus.edu.cn",
        "role": "student",
        "avatar": "🧑‍🎓",
        "clubId": null,
        "clubName": null
      }
    }
  }
  ```

- 错误码：1003 信息不完整；1004 该学号已注册
- 核心后端演示阶段使用学籍白名单，姓名、学号、邮箱需匹配预置记录；不匹配返回 1002。

### 2.3 POST /api/auth/logout — 登出

- 所需角色：登录（任意角色）
- 请求参数：无（依赖 `Authorization` 头）
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": null }
  ```

### 2.4 POST /api/auth/password/forgot — 密码找回

- 所需角色：公开
- 请求参数

  | 字段      | 类型   | 必填 | 说明                   |
  | --------- | ------ | ---- | ---------------------- |
  | studentNo | string | 是   | 学号                   |
  | email     | string | 是   | 注册邮箱，需与学号匹配 |

- 响应示例（后端向邮箱发送重置链接）

  ```json
  { "code": 0, "message": "重置链接已发送至邮箱", "data": null }
  ```

- 错误码：1002 学籍信息不匹配

### 2.5 POST /api/auth/student-verify — 学生身份校验

- 所需角色：公开
- 请求参数：`studentNo`(string, 必填)、`email`(string, 必填)
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": { "verified": true, "name": "林晓" }
  }
  ```

---

## 3. 用户与个人中心（Xmind 网页 5）

### 3.1 GET /api/user/profile — 获取当前登录用户资料

- 所需角色：登录（任意角色）
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "u-club",
      "name": "陈光影",
      "studentNo": "2021002",
      "email": "chensy@campus.edu.cn",
      "role": "clubAdmin",
      "avatar": "📷",
      "clubId": "c-1",
      "clubName": "摄影社"
    }
  }
  ```

### 3.2 PUT /api/user/profile — 修改个人资料

- 所需角色：登录（本人）
- 请求参数

  | 字段   | 类型   | 必填 | 说明              |
  | ------ | ------ | ---- | ----------------- |
  | name   | string | 否   | 姓名              |
  | email  | string | 否   | 邮箱              |
  | avatar | string | 否   | 头像 URL 或 emoji |

- 响应示例：同 3.1（返回更新后的用户对象）

### 3.3 PUT /api/user/password — 修改密码（账号安全设置）

- 所需角色：登录（本人）
- 请求参数：`oldPassword`(string, 必填)、`newPassword`(string, 必填, ≥6 位)
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": null }
  ```

- 错误码：1005 原密码不正确；1003 新密码不合法

### 3.4 GET /api/user/footprints — 燕园活动足迹档案（不分页）

- 所需角色：登录
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [
      {
        "id": "fp-a-7",
        "activityId": "a-7",
        "title": "秋季读书分享会",
        "clubName": "文学社",
        "finishedAt": "2026-10-03T13:00:00.000Z"
      }
    ]
  }
  ```

### 3.5 GET /api/user/applications — 我的入社申请记录（不分页）

- 所需角色：student / clubAdmin（本人记录）
- 请求参数：无（后端按 token 识别用户）
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [
      {
        "id": "ap-3",
        "clubId": "c-3",
        "clubName": "辩论社",
        "applicantName": "林晓",
        "message": "想锻炼表达能力，希望加入辩论社。",
        "status": "pending",
        "createdAt": "2026-10-11T02:00:00.000Z",
        "reviewedAt": null
      }
    ]
  }
  ```

### 3.6 GET /api/user/activity-registrations — 我的活动报名记录（不分页）

- 所需角色：student / clubAdmin
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [
      {
        "id": "rg-1",
        "activityId": "a-1",
        "title": "秋日校园摄影大赛",
        "clubName": "摄影社",
        "startTime": "2026-10-20T06:00:00.000Z",
        "status": "registered",
        "createdAt": "2026-10-12T02:00:00.000Z"
      }
    ]
  }
  ```

---

## 4. 社团（Xmind 网页 1 / 3 / 4）

### 4.1 GET /api/clubs — 社团列表（分页）

- 所需角色：公开
- 请求参数（query）

  | 字段     | 类型   | 必填 | 说明                                            |
  | -------- | ------ | ---- | ----------------------------------------------- |
  | keyword  | string | 否   | 模糊匹配社团名称 / 简介 / 标签                  |
  | category | string | 否   | 社团分类，取值见 1.6；`全部类型` 或不传表示不限 |
  | page     | number | 否   | 页码，默认 1                                    |
  | pageSize | number | 否   | 每页条数，默认 10（前端广场页传 8）             |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "list": [
        {
          "id": "c-1",
          "name": "摄影社",
          "category": "文化艺术",
          "logo": "📷",
          "description": "用镜头记录校园瞬间，定期组织摄影培训与作品展览。",
          "memberCount": 128,
          "foundedAt": "2015-09-01",
          "tags": ["摄影", "校园纪实", "户外活动"]
        }
      ],
      "total": 8,
      "page": 1,
      "pageSize": 8
    }
  }
  ```

### 4.2 GET /api/clubs/categories — 社团分类枚举（不分页）

- 所需角色：公开
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": ["学术科技", "文化艺术", "体育竞技", "志愿服务"]
  }
  ```

### 4.3 GET /api/clubs/recommended — 首页社团推荐（不分页）

- 所需角色：公开
- 请求参数：`limit`(number, 否, 默认 4)
- 响应示例：同 4.1 的 `list` 元素数组

### 4.4 GET /api/clubs/{id} — 社团详情

- 所需角色：公开
- 路径参数：`id`(string, 必填) 社团 ID
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "c-1",
      "name": "摄影社",
      "category": "文化艺术",
      "logo": "📷",
      "description": "用镜头记录校园瞬间，定期组织摄影培训与作品展览。",
      "introduction": "摄影社成立于 2015 年，下设外拍组、后期组、器材组……",
      "memberCount": 128,
      "foundedAt": "2015-09-01",
      "tags": ["摄影", "校园纪实", "户外活动"],
      "myStatus": "pending",
      "notices": [
        {
          "id": "n-1",
          "title": "秋季招新截止提醒",
          "content": "本学期招新将于两周后截止，请有意向的同学尽快提交入社申请。",
          "publishedAt": "2026-10-11T02:00:00.000Z"
        }
      ],
      "recentActivities": [
        {
          "id": "a-1",
          "clubId": "c-1",
          "clubName": "摄影社",
          "title": "秋日校园摄影大赛",
          "cover": "🍂",
          "description": "以\"秋日校园\"为主题征集摄影作品。",
          "location": "大学生活动中心展厅",
          "startTime": "2026-10-20T06:00:00.000Z",
          "endTime": "2026-10-20T09:00:00.000Z",
          "status": "published",
          "capacity": 80,
          "registeredCount": 46,
          "type": "比赛"
        }
      ]
    }
  }
  ```

- 错误码：1404 社团不存在

> `myStatus` 为当前登录用户与该社团的关系，取值 `none`(未申请) / `pending`(待审核) / `approved`(已通过) / `rejected`(已拒绝) / `member`(已是成员)；未登录时为 `null`。仅本详情接口返回，列表接口不含该字段（避免逐条查询）。

### 4.5 PUT /api/clubs/{id} — 编辑社团资料（管理后台「社团资料编辑分区」）

- 所需角色：clubAdmin（仅本社团）/ admin
- 请求参数

  | 字段         | 类型     | 必填 | 说明                            |
  | ------------ | -------- | ---- | ------------------------------- |
  | name         | string   | 否   | 社团名称                        |
  | description  | string   | 否   | 一句话简介（卡片展示）          |
  | introduction | string   | 否   | 详细介绍（**纯文本**，可含换行） |
  | logo         | string   | 否   | 头像 URL 或 emoji               |
  | tags         | string[] | 否   | 标签，最多 5 个                 |

- 响应示例：同 4.4（返回更新后的详情）
- 错误码：403 只能管理自己所属的社团；1404 社团不存在

> `description` 与 `introduction` 均为纯文本契约：前端按文本渲染，后端写入时会剥离全部 HTML 标签（`<p>`、`<script>` 等），历史数据在读取时同样归一，因此不会在页面出现裸露标签。

### 4.6 POST /api/clubs/{id}/applications — 提交入社申请

- 所需角色：student / clubAdmin（社长只能申请加入其他社团）
- 请求参数：`message`(string, 否, ≤200 字) 申请理由
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "ap-1729900000000",
      "clubId": "c-1",
      "clubName": "摄影社",
      "applicantName": "林晓",
      "message": "热爱摄影，希望加入学习后期。",
      "status": "pending",
      "createdAt": "2026-10-13T02:00:00.000Z",
      "reviewedAt": null
    }
  }
  ```

- 错误码：1409 已提交过该社团的申请；1404 社团不存在
- 副作用：向该社团 clubAdmin 推送一条 `type=application` 的通知

### 4.7 GET /api/clubs/{id}/applications — 入社申请列表（分页，招新审核分区）

- 所需角色：clubAdmin（仅本社团）/ admin
- 请求参数（query）：`status`(string, 否, pending/approved/rejected)、`page`、`pageSize`
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "list": [
        {
          "id": "ap-1",
          "clubId": "c-1",
          "clubName": "摄影社",
          "applicantName": "王小明",
          "message": "热爱风光摄影，有自己的相机。",
          "status": "pending",
          "createdAt": "2026-10-12T02:00:00.000Z",
          "reviewedAt": null
        }
      ],
      "total": 2,
      "page": 1,
      "pageSize": 10
    }
  }
  ```

### 4.8 PUT /api/clubs/{id}/applications/{appId} — 审核入社申请

- 所需角色：clubAdmin（仅本社团）/ admin
- 请求参数：`action`(string, 必填, `approve` | `reject`)、`comment`(string, 否) 审核意见
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "ap-1",
      "clubId": "c-1",
      "clubName": "摄影社",
      "applicantName": "王小明",
      "message": "热爱风光摄影，有自己的相机。",
      "status": "approved",
      "createdAt": "2026-10-12T02:00:00.000Z",
      "reviewedAt": "2026-10-13T03:00:00.000Z"
    }
  }
  ```

- 错误码：1410 该申请已处理；1003 action 非法
- 副作用：`approve` 时社团 `memberCount +1` 并新增成员记录；向申请人推送 `type=application` 通知

### 4.9 GET /api/clubs/{id}/members — 成员列表（不分页）

- 所需角色：clubAdmin（仅本社团）/ admin
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [
      { "id": "m-1", "name": "陈光影", "role": "owner", "joinedAt": "2025-09-08T02:00:00.000Z" },
      { "id": "m-2", "name": "赵一帆", "role": "officer", "joinedAt": "2025-12-08T02:00:00.000Z" }
    ]
  }
  ```

### 4.10 PUT /api/clubs/{id}/members/{memberId} — 成员权限管理

- 所需角色：clubAdmin（仅本社团，且不能变更 owner）/ admin
- 请求参数

  | 字段   | 类型   | 必填 | 说明                                     |
  | ------ | ------ | ---- | ---------------------------------------- |
  | role   | string | 否   | `member` \| `officer`，调整成员角色      |
  | action | string | 否   | 传 `remove` 表示移除成员（与 role 互斥） |

- 响应示例：返回变更后的成员对象；`action=remove` 时返回被移除成员
- 错误码：1404 成员不存在；403 无权操作 owner

### 4.11 POST /api/clubs/{id}/recruitments — 发布招新帖

- 所需角色：clubAdmin（仅本社团）/ admin
- 请求参数：`title`(string, 必填)、`content`(string, 必填)、`deadline`(string, 必填, `YYYY-MM-DD`)
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "rc-1729900000000",
      "clubId": "c-1",
      "title": "摄影社秋季招新帖",
      "content": "招收热爱摄影的新成员，不限器材基础，提供培训。",
      "deadline": "2026-10-27",
      "createdAt": "2026-10-13T02:00:00.000Z"
    }
  }
  ```

### 4.12 GET /api/clubs/{id}/recruitments — 招新帖列表（不分页）

- 所需角色：公开
- 请求参数：无
- 响应示例：同 4.11 的 `data` 数组

### 4.13 POST /api/uploads/image — 上传图片（社团头像 / 背景图）

- 所需角色：登录（任意角色）
- 请求方式：`multipart/form-data`，字段 `file`（文件内容）
- 限制：仅支持 jpg / png / webp / gif，文件不超过 2MB；按文件内容（magic bytes）校验真实格式，不信任扩展名
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": { "url": "/api/uploads/9c5f4a8d3b2e1f0a6d7c8b9e4a5f0c1d.png" } }
  ```

- 说明：`data.url` 为服务端相对路径，前端展示时在开发模式补上 `VITE_API_BASE_URL`。文件以 uuid 文件名存到服务端 `UPLOAD_DIR`（未配置时默认 `backend/uploads`），保存在 releases 目录之外，换版本不丢图
- 错误码：401 未登录；1003 非图片内容、类型不支持、超过 2MB

### 4.14 GET /api/uploads/{filename} — 读取已上传图片（公开）

- 所需角色：公开
- 路径参数：`filename`（`32位hex` + 小写扩展名 jpg / png / webp / gif）
- 响应：图片二进制，`FileResponse` 带正确 `media_type`
- 错误码：1404 文件名不合法或文件不存在

---

## 5. 活动（Xmind 网页 1 / 3 / 4 + 活动详情页）

### 5.1 GET /api/activities — 活动列表（分页）

- 所需角色：公开（未传 `status` 时只返回 `published` 与 `finished`）
- 请求参数（query）

  | 字段            | 类型   | 必填 | 说明                                                                         |
  | --------------- | ------ | ---- | ---------------------------------------------------------------------------- |
  | keyword         | string | 否   | 匹配活动标题 / 描述                                                          |
  | clubId          | string | 否   | 限定社团（社团详情页历史活动用）                                             |
  | category        | string | 否   | 按社团分类过滤                                                               |
  | startDate       | string | 否   | `YYYY-MM-DD`，活动开始日期下限                                               |
  | endDate         | string | 否   | `YYYY-MM-DD`，活动开始日期上限                                               |
  | status          | string | 否   | `draft` / `published` / `unpublished` / `finished`（管理后台活动管理分区用） |
  | page / pageSize | number | 否   | 分页                                                                         |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "list": [
        {
          "id": "a-1",
          "clubId": "c-1",
          "clubName": "摄影社",
          "title": "秋日校园摄影大赛",
          "cover": "🍂",
          "description": "以\"秋日校园\"为主题征集摄影作品。",
          "location": "大学生活动中心展厅",
          "startTime": "2026-10-20T06:00:00.000Z",
          "endTime": "2026-10-20T09:00:00.000Z",
          "status": "published",
          "capacity": 80,
          "registeredCount": 46,
          "type": "比赛"
        }
      ],
      "total": 7,
      "page": 1,
      "pageSize": 10
    }
  }
  ```

### 5.2 GET /api/activities/upcoming — 近期活动 / 首页活动预告（不分页）

- 所需角色：公开
- 请求参数：`limit`(number, 否, 默认 5)
- 说明：只返回 `status=published` 且 `startTime >= now` 的活动，按开始时间升序
- 响应示例：同 5.1 的 `list` 元素数组

### 5.2.1 GET /api/activities/trending — 活动热度榜

- 公开接口。可选参数 `limit` 为 1 到 100 的整数，默认 5。
- 从全部已发布、未删除且尚未开始的活动中按热度降序取前 N 项。同分时先按开始时间升序，再按活动 ID 升序。
- 每次查询统计最近 72 小时（含起点）的有效报名数 × 10 + 访问次数 + 搜索进入次数 × 2。取消的报名不计分，重新报名按新时间计算。活动原有的 `registeredCount` 仍表示全部有效报名人数。
- 社团详情的 `recentActivities` 也返回相同口径的 `heatScore`。

```json
{ "code": 0, "message": "ok", "data": [{ "id": "a-1", "title": "摄影交流会", "clubName": "摄影社", "heatScore": 13 }] }
```

### 5.2.2 POST /api/activities/{id}/view — 记录活动访问

- 仅登录用户，提交 `{ "fromSearch": true }` 表示从站内搜索或 AI 找活动的结果进入。普通访问提交 `{}` 或 `{ "fromSearch": false }`。成功返回 `data: null`。
- 在详情页成功打开后上报。报名后的刷新和 AI 引用资料不触发。身份取自登录令牌，时间由服务器确定。
- 每个账号对每个活动按北京时间每天最多计 1 次访问及 1 次搜索进入。分别保留当天最后一次访问、最后一次搜索进入的时间，独立判断是否仍在 72 小时内。搜索进入同时计一次访问。仅出现在搜索结果中不会得分。
- 未登录返回 401，活动不存在或已删除返回 1404，未发布或已开始返回 1410。

### 5.3 GET /api/activities/{id} — 活动详情

- 所需角色：公开（`draft` / `unpublished` 状态仅 clubAdmin / admin 可见）
- 路径参数：`id`(string, 必填)
- 响应示例：同 5.1 的 `list` 元素对象，另附 `registered`(boolean, 当前登录用户是否已报名，未登录为 false)

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "a-1",
      "title": "秋日校园摄影大赛",
      "status": "published",
      "registered": true,
      "registeredCount": 46,
      "capacity": 80
    }
  }
  ```

- 错误码：1404 活动不存在

### 5.4 POST /api/activities — 新建活动（管理后台「活动管理分区」）

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数

  | 字段        | 类型   | 必填 | 说明                          |
  | ----------- | ------ | ---- | ----------------------------- |
  | title       | string | 是   | 活动标题                      |
  | description | string | 是   | 活动描述                      |
  | location    | string | 是   | 活动地点                      |
  | startTime   | string | 是   | ISO 时间                      |
  | endTime     | string | 是   | ISO 时间，需晚于 startTime    |
  | capacity    | number | 是   | 名额上限                      |
  | type        | string | 是   | 活动类型，取值见 1.6          |
  | cover       | string | 否   | 封面 URL 或 emoji             |
  | clubId      | string | 否   | 仅 admin 需要传，指定归属社团 |

- 响应示例：新建活动默认 `status=draft`（草稿），返回完整活动对象（结构同 5.1 列表项）
- 错误码：1003 标题等必填项缺失；403 无权在该社团下建活动

### 5.5 PUT /api/activities/{id} — 编辑活动

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数：同 5.4，全部可选（只传需要修改的字段）
- 响应示例：返回更新后的活动对象
- 说明：已发布活动编辑后仍保持 `published`；草稿编辑后仍为 `draft`

### 5.6 POST /api/activities/{id}/publish — 发布活动（草稿 → 已发布）

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数：无
- 响应示例：返回 `status=published` 的活动对象
- 副作用：向当前社团成员推送 `type=activity` 的「活动上新提醒」；关注功能暂未实现
- 错误码：1410 活动已发布

### 5.7 POST /api/activities/{id}/unpublish — 下架活动

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数：无
- 响应示例：返回 `status=unpublished` 的活动对象
- 错误码：1410 活动当前状态不可下架

### 5.8 DELETE /api/activities/{id} — 删除活动

- 所需角色：clubAdmin（本社团，仅可删 `draft`）/ admin
- 请求参数：无
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": null }
  ```

- 错误码：1410 已发布或已结束活动不可删除；存在有效报名的活动不可删除。后端保留已取消报名的历史关联并对活动做软删除。

### 5.9 POST /api/activities/{id}/registrations — 活动报名

- 所需角色：student / clubAdmin
- 请求参数：无（用户由 token 识别）
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "rg-1729900000000",
      "activityId": "a-1",
      "userId": "u-student",
      "userName": "林晓",
      "status": "registered",
      "createdAt": "2026-10-13T02:00:00.000Z"
    }
  }
  ```

- 错误码：1411 报名人数已满；1412 活动未发布；1409 已报名
- 副作用：`registeredCount +1`

### 5.10 DELETE /api/activities/{id}/registrations — 取消报名

- 所需角色：student / clubAdmin（本人报名记录）
- 请求参数：无
- 响应示例：`{ "code": 0, "message": "ok", "data": null }`
- 错误码：1404 未找到报名记录；1410 活动已开始，不可取消
- 副作用：`registeredCount -1`（不小于 0）

---

## 6. 场地与物资预约（Xmind 网页 4「场地物资预约分区」）

### 6.1 GET /api/venues — 场地与可预约时段（不分页）

- 所需角色：登录（任意角色）
- 请求参数（query）：`date`(string, 否, `YYYY-MM-DD`) 只返回指定日期的时段
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [
      {
        "id": "v-1",
        "name": "大学生活动中心 305",
        "location": "大学生活动中心三楼",
        "slots": [
          { "date": "2026-10-14", "timeSlot": "14:00-16:00", "available": true },
          { "date": "2026-10-14", "timeSlot": "19:00-21:00", "available": false }
        ]
      }
    ]
  }
  ```

### 6.2 POST /api/venue-reservations — 提交场地 / 物资预约

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数

  | 字段     | 类型     | 必填 | 说明                                      |
  | -------- | -------- | ---- | ----------------------------------------- |
  | venueId  | string   | 是   | 场地 ID                                   |
  | date     | string   | 是   | `YYYY-MM-DD`                              |
  | timeSlot | string   | 是   | 时段，如 `19:00-21:00`                    |
  | purpose  | string   | 是   | 用途说明                                  |
  | items    | string[] | 否   | 随场地预约的物资，如 `["投影仪", "白板"]` |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "vr-1729900000000",
      "venueId": "v-1",
      "venueName": "大学生活动中心 305",
      "clubId": "c-1",
      "clubName": "摄影社",
      "date": "2026-10-17",
      "timeSlot": "19:00-21:00",
      "purpose": "摄影社例会与评片会",
      "items": ["投影仪", "白板"],
      "status": "pending",
      "createdAt": "2026-10-13T02:00:00.000Z"
    }
  }
  ```

- 错误码：1413 时段不存在；1414 时段已被占用；1404 场地不存在

> 实现说明：每个场地的 `timeSlots` 模板存库，接口按「今日起 14 天」动态展开为 `slots`；`available` 由状态为 `pending` / `approved` 的预约单实时推导，被拒绝的预约会释放时段。提交预约以社团名义进行，本阶段仅 `clubAdmin` 可为自己所属社团提交，`admin` 无代提交入口（返回 403）。`data` 中的 `comment`、`reviewedAt` 为审批后字段，未审批时为 `null`。

### 6.3 GET /api/venue-reservations — 预约单列表（分页）

- 所需角色：clubAdmin（只返回本社团）/ admin（可看全部）
- 请求参数（query）：`status`(string, 否, pending/approved/rejected)、`clubId`(string, 否, 仅 admin 有效)、`page`、`pageSize`
- 响应示例：分页结构，`list` 元素同 6.2 的 `data`

### 6.4 PUT /api/venue-reservations/{id} — 审批预约单

- 所需角色：admin
- 请求参数：`action`(string, 必填, `approve` | `reject`)、`comment`(string, 否)
- 响应示例：返回更新后的预约单（`status` 为 `approved` / `rejected`）
- 副作用：向提交方 clubAdmin 推送 `type=venue` 的「场地预约审批反馈」通知
- 错误码：1410 该预约单已审批；1003 action 非法

---

## 7. 社团知识库与 AI 问答（Xmind 网页 4「知识库上传分区」+ 网页 7）

> 实现状态：后端与前端界面已实现（需迁移 0004；问答另需配置模型密钥）。

### 7.0 可见级别与访问规则

每个文档有归属社团 `clubId` 和可见级别 `visibility`，文本片段继承二者。级别逐级包含：能看高级别者也能看全部更低级别。

| visibility | 级别 | 可检索者                                           |
| ---------- | ---- | -------------------------------------------------- |
| public     | 1    | 所有登录用户                                       |
| member     | 2    | 本社团成员及以上                                   |
| officer    | 3    | 本社团骨干（`officer`）及以上                      |
| manager    | 4    | 本社团社长（`owner`）和管理该社团的 clubAdmin      |

- 问答（7.4）与检索（7.5）按调用者本人的级别过滤，**admin 没有额外权限**，只能检索 public 以及自己作为成员或管理者的社团内容。
- admin 的特殊权限仅限：上传／删除任意社团文档（7.1、7.3）、查看全部知识库文档元数据列表（7.2，不含正文）、查看审计日志（7.9）。
- 请求中的 `clubId` 只用于缩小范围，不扩大权限。社团不存在返回 1404；社团存在则只在该社团内按调用者级别过滤，读取类接口不因此返回 403。
- 对话及消息只有创建者可读取、续写和删除。其他任何人（含社团管理者和 admin）访问时，返回结果与对话不存在完全相同（HTTP 200／1404「对话不存在」），不泄露是否存在。
- 本章 HTTP 状态码沿用现有核心接口惯例：资源不存在或不可见（社团、文档、对话）一律 HTTP 200／1404；无操作权限 HTTP 403／403；未登录 HTTP 401／401；参数错误 HTTP 200／1003；AI 服务异常 HTTP 503／5000。第 12 章管理员账号接口的 HTTP 404／1404 不适用于本章。
- 正文查看（7.5.1）与可读文档浏览（7.5.2）沿用问答与检索的文档可见级别。服务端保存提取后的文字片段，上传的原始文件在解析后即丢弃。

**平台数据（问答的另一类来源）**：除知识库文档外，问答还可能带入网站已公开的信息，以便回答“有哪些社团、近期有什么活动、公告、怎么用网站”。规则：

- **与调用者无关。** 平台数据只取匿名访客就能在 `GET /api/clubs`、`/api/activities` 等接口看到的内容，所有登录用户（含社长和 admin）得到的结果相同，没有额外权限。草稿、已下架、已删除的活动一律不带入，即使调用者能在管理接口看到。`clubId` 只缩小范围。
- **不含个人数据。** 不带入用户、成员名单、入社申请、活动报名人员、通知、场地与预约；社团只带成员**人数**，活动只带名额与已报名**人数**。
- **确定性关键词规则，不调用模型判断。** 问题命中规则才带入对应类别；没有任何命中时不带入平台数据。每类有条数与字数上限：

  | 类型（`type`）  | 触发                                                       | 条数 | 每条正文上限                     |
  | --------------- | ---------------------------------------------------------- | ---- | -------------------------------- |
  | `club`          | 社团名称、社团标签、四个分类名之一，或含“社团”             | 5    | 简介 200 字、详细介绍 300 字     |
  | `club_list`     | 与 `club` 同时触发，且命中的社团超过 5 个                  | 1 份 | 每个社团一行（名称、分类），最多列 50 个 |
  | `activity`      | 含“活动、近期、最近、即将、报名、讲座、比赛”，或某活动标题 | 5    | 简介 200 字                      |
  | `notice`        | 含“公告、通知”                                             | 5    | 300 字                           |
  | `recruitment`   | 含“招新、招募、纳新”                                       | 3    | 300 字                           |
  | `guide`         | 含某一节自己的关键词（如“注册、报名、个人中心、社长后台、知识库”）；“怎么、如何、使用”等泛词单独出现不触发 | 2 节 | 每节 800 字      |

  **社团名单（`club_list`）**：命中的社团多于 5 个时（例如问“学校有哪些社团”），详细介绍仍只带前 5 个，另附一份“全部社团名单”，只含名称和分类，让回答能说全有哪些社团；超过 50 个时只列前 50 个并注明未列出的数量。名单与角色无关，不含成员、申请或联系方式，在提示词中紧跟网站使用说明、排在各社团详细介绍之前。模型被要求：名单里没有详细介绍的社团，只能说明名称和分类，不得编造其他信息。命中的社团不超过 5 个、或用 `clubId` 限定了社团时没有名单。

  网站使用说明（`guide`）来自仓库中的 `backend/app/site_guide.py`，所有登录用户可见，不受 `clubId` 影响，只写代码里实际存在的功能；改功能时须同步修改。平台来源合计不超过 4000 字，网站说明排在最前，超出时丢弃排在后面的。问题点名了某个社团（或指定了 `clubId`）时，活动、公告、招新只取该社团的。
- **时间以结束时间为准。** “近期”指尚未结束的已发布活动，“往期”指已结束的；活动状态字段由后台任务延迟更新，不作判断依据。送入模型的时间统一转为北京时间，并附当前北京时间。
- **同样按不可信内容处理。** 社团简介、活动描述、公告等由社团自行编辑，与知识库片段一样会先去除标签、中和分隔符，行首的来源编号样式也会被替换。

### 7.1 POST /api/kb/documents — 上传知识库文档

- 所需角色：clubAdmin（本社团）/ admin
- 请求方式：`multipart/form-data`
- 请求参数

  | 字段       | 类型   | 必填 | 说明                                                                     |
  | ---------- | ------ | ---- | ------------------------------------------------------------------------ |
  | file       | File   | 是   | 扩展名为 pdf / docx / md / txt，大小 ≤10MB（10485760 字节）              |
  | visibility | string | 是   | `public` / `member` / `officer` / `manager`                              |
  | clubId     | string | 否   | admin 必填；clubAdmin 省略时取本人管理的社团，传其他社团返回 403         |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "id": "kb-1",
      "clubId": "c-1",
      "clubName": "摄影社",
      "title": "摄影社章程.pdf",
      "size": 245760,
      "visibility": "public",
      "uploadedBy": "陈光影",
      "uploadedAt": "2026-10-13T02:00:00.000Z"
    }
  }
  ```

- `title` 为净化后的文件名（去除路径与控制字符），最长 255。
- txt / md 按 UTF-8（可带 BOM）解码，失败后按 GB18030 解码，仍失败视为解析失败。
- pdf 在独立子进程中解析，每个服务进程同时最多解析 2 个；名额已满时不排队，直接返回 HTTP 200／1003「服务繁忙，请稍后重试」，稍后可原样重试。
- 请求体大小在读取请求体和鉴权之前按请求头检查：`Content-Length` 超过 10551296 字节（10MB 加 64KB 的 multipart 余量）时直接返回 HTTP 200／1003「文件不能超过 10MB」并关闭连接；缺少 `Content-Length`、该头出现多次、值不是非负整数，或使用分块传输（带 `Transfer-Encoding`）返回 HTTP 200／1003「上传请求必须带有 Content-Length」。值超过 12 位数字（含前导零）按超限处理。这两种情况下未登录请求同样得到 1003。浏览器以 `FormData` 上传时会自动带 `Content-Length`。
- 错误码：1003 缺少字段、`visibility` 非法、扩展名不支持、超过 10MB、空文件、解析失败、提取不到文字（如扫描版 pdf）、提取文字超过 100 万字符、docx 解压后总量超过 50 MB、pdf 页数超过上限（默认 500 页，`KB_PDF_MAX_PAGES`）、pdf 解析超时（默认 30 秒，`KB_PDF_TIMEOUT_SECONDS`）、pdf 解析名额已满；HTTP 403／403 无管理权限；HTTP 200／1404 社团不存在

### 7.2 GET /api/kb/documents — 知识库文档列表（分页）

- 所需角色：登录
- 请求参数（query）：`clubId`(string, 否)、`page`、`pageSize`
- 返回调用者按 7.0 可见的未删除文档；admin 返回全部社团的文档元数据。按上传时间倒序。
- 响应示例：分页结构，`list` 元素同 7.1 的 `data`
- 错误码：HTTP 200／1404 社团不存在

### 7.3 DELETE /api/kb/documents/{id} — 删除知识库文档

- 所需角色：clubAdmin（本社团）/ admin
- 请求参数：无
- 文档软删除，其文本片段立即删除，之后不再出现在列表和检索中。
- 响应示例：`{ "code": 0, "message": "ok", "data": null }`
- 错误码：HTTP 200／1404 文档不存在或已删除；HTTP 403／403 无管理权限
- 决定（2026-12-05）：无权管理的现存文档返回 HTTP 403／403，不存在的文档返回 HTTP 200／1404，两者保持区分。理由：文档 id 为随机 UUID、无法枚举，区分只能让已持有某个 id 的人得知它仍然存在，不泄露标题、归属社团或内容；403 对管理者更清晰（能区分“没有权限”和“文档已不在”）。这是 7.0 中“不可见资源返回 1404”的例外，仅适用于本管理操作。

### 7.4 POST /api/ai/chat — RAG 问答（网页 7「RAG 问答对话窗口」）

- 所需角色：登录
- 请求参数

  | 字段           | 类型   | 必填 | 说明                                                  |
  | -------------- | ------ | ---- | ----------------------------------------------------- |
  | question       | string | 是   | 去除首尾空白后非空，≤500 字                           |
  | clubId         | string | 否   | 限定检索某个社团的知识库及公开平台数据                 |
  | conversationId | string | 否   | 续聊已有对话；省略则新建对话                          |
  | documentId     | string | 否   | 指定本轮使用的一份知识库文档，1–36 个字符             |
  | platformSource | object | 否   | 指定一条公开来源，`type` 为 `club` 或 `activity`，`id` 为 1–36 个字符 |

- 请求不接受 `history`。历史由后端读取该对话最近 10 条消息。从对话中第一个曾向模型送入当前无权访问或已删除文档的问答轮次起（无论该文档是否出现在返回的 `references` 中），该轮及其之后的全部轮次都不再发给模型（即使后续轮次只引用了公开资料，也可能复述过其中内容）；该轮已超出最近 10 条时同样生效。本人仍可查看完整对话。
- 续聊时以对话创建时的 `clubId` 为准：省略 `clubId` 即沿用；传入值与之不一致返回 1003（创建时未限定社团的对话，续聊不得再传 `clubId`）。
- 传入 `documentId` 时，按当前用户权限和对话社团范围校验文档及片段。本轮的知识库检索限定在该文档，优先取与当前问题相关的片段，无命中时从该文档开头取片段。片段数量仍受 `KB_TOP_K` 限制，网站公开来源按原规则匹配。
- 文档不存在、已删除、当前不可见或不属于对话限定社团时均返回 HTTP 200／1404「文档不存在或不可查看」。文档可见且没有可用于问答的文字时返回 HTTP 200／1003「这份文档没有可用于问答的文字」。页面和浮窗在后续提问中继续提交选中的 `documentId`，每轮重新校验权限。移除或替换资料、新建或切换对话后结束该选择。
- `platformSource` 与 `documentId` 互斥，同时传入返回 1003。传入 `platformSource` 时，本轮只重新读取该条公开社团或活动，跳过其他平台来源和知识库检索。可继续使用通过权限校验的会话历史。
- 该来源不存在、已删除、不再公开或超出对话社团范围时，返回 HTTP 200／1404「来源不存在或不可查看」，不保存问答、不调用模型。有效来源沿用社团或活动引用及详情页跳转。
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "conversationId": "conv-1",
      "answer": "根据《摄影社章程.pdf》，社团例会每周三 19:00 举行。",
      "references": [
        { "type": "document", "id": "kb-1", "docId": "kb-1", "title": "摄影社章程.pdf" },
        { "type": "activity", "id": "a-1", "title": "秋日校园摄影大赛", "clubId": "c-1" }
      ]
    }
  }
  ```

- `references` 元素（来源类型 `type`）：

  | 字段   | 类型   | 说明                                                                                   |
  | ------ | ------ | -------------------------------------------------------------------------------------- |
  | type   | string | `document`（知识库文档）/ `club`（社团）/ `club_list`（全部社团名单）/ `activity`（活动）/ `notice`（社团公告）/ `recruitment`（招新）/ `guide`（网站说明） |
  | id     | string | 对应记录的 id；文档为文档 id，`guide` 为说明小节 id，`club_list` 固定为 `club-directory` |
  | docId  | string | 仅 `type` 为 `document` 时存在，与 `id` 相同（保留的旧字段）                           |
  | title  | string | 来源标题                                                                               |
  | clubId | string | 仅社团、活动、公告、招新存在，所属社团 id，供前端跳转                                  |

  前端标签形如“活动｜秋日校园摄影大赛”；社团名单标签为“社团名单｜全部社团名单”，跳转社团广场 `/clubs`；社团跳转 `/clubs/:id`，活动跳转 `/activities/:id`，公告和招新跳转所属社团 `/clubs/:clubId`；文档引用打开正文弹窗，按 7.5.1 重新校验读取权限；网站说明仅显示标签。

- 模型被要求在回答最后另起一行输出 `引用:[编号]`（编号对应送入的资料序号）。服务端解析该行并从 `answer` 中删除，`references` 只包含被引用编号对应的文档（去重），只含调用者有权访问的文档。编号越界的忽略；没有引用行或没有任何有效编号时，`references` 退回为全部检索到的文档。去掉引用行后回答为空时按模型返回为空处理（503／5000）。
- 每次最多向模型送入相关度最高的 3 个知识库片段（`KB_TOP_K`，1–20），另加 7.0 所述的平台来源。编号先排知识库片段，再排平台来源（其中网站说明在最前），`引用:[编号]` 对应这一统一编号。
- 没有检索到任何知识库片段、也没有触发任何平台数据规则时不调用模型，`answer` 固定为 `抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。`（旧版“资料中没有相关信息”仍按无命中处理），`references` 为 `[]`。回答为该固定语句时 `references` 同样为空。
- **检索词与标题命中。** 问答先按文件标题找文档，再做正文全文检索，合并后总数仍受 `KB_TOP_K` 限制：标题命中的片段（至多 2 个文档，每个取开头 2 个片段，最佳命中的文档优先）排在前面，总数不超过 `KB_TOP_K`−1（至少留一个位置给全文结果；`KB_TOP_K` 为 1 时不取标题片段），不受 `KB_MIN_SCORE` 限制。标题匹配**只在调用者有权访问的文档里进行**（先按 7.0 过滤，无权文档的标题不参与匹配、不影响结果；`clubId` 只缩小范围；admin 没有额外权限）。规则：去掉扩展名和开头的编号前缀（如 `02_`）；文件名里的可见级别词（公开、会员、成员、骨干、管理者）和泛词（社团、资料、说明、通知、文档、文件、内容、信息、公告、介绍、简介）都当作分隔符，把标题拆成核心词（如“招新说明汇总表”得到“招新”“汇总表”）；任一核心词完整出现在问题里，或与问题有 ≥3 个字符的公共子串即命中；泛词本身永远不命中（“社团”不命中“社团章程”），纯数字不算。
- **追问拼接。** 当前问题不超过 `KB_FOLLOWUP_MAX_CHARS`（默认 15）个字符，且上一轮的助手消息有来源（保存的来源数 >0；上一轮没有命中、或模型回答了“资料中没有相关信息”的不算）时，检索词为“上一轮用户问题 + 空格 + 当前问题”，总长度不超过 200 字符（超出时截短上一轮问题）。上一轮问题只取服务端保存的、历史截断之后仍可用的最近一条，不接受客户端传入任何历史；被截断的轮次不参与拼接。拼接只用于知识库检索和平台数据的触发判断，送入模型的【问题】、保存的消息和审计里的 `questionLength` 仍是当前问题原文。`KB_FOLLOWUP_MAX_CHARS=0` 表示不拼接。
- 历史截断同样适用于平台来源：曾送入模型的活动已下架或删除、所属社团不存在时，该轮及之后的轮次不再作为历史发给模型（见 7.10）。
- **每日调用额度。** 每个账号默认每天可调用模型 20 次（`LLM_USER_DAILY_LIMIT`），按北京时间自然日计数，零点使用新一天的额度。普通问答和流式问答共用账号额度，打开新对话或重新登录都沿用当天计数。全站各账号额度独立。
- 通过检查且有来源的请求在开始模型调用前占用一次额度。占用成功后，同一轮即使停止生成、上游超时或失败也计一次。未进入模型调用阶段的请求不占用额度，包括无来源时的固定回复。额度不足时不调用模型，保留输入草稿，不保存该轮对话，审计记 `denied` 和 `errorCode=429`，`hitCount` 为 0。
- 错误码：

  | HTTP | code | message          | 场景                                                       |
  | ---- | ---- | ---------------- | ---------------------------------------------------------- |
  | 200  | 1003 | 参数提示         | 问题为空或超长、`clubId` 与对话不一致                      |
  | 200  | 1404 | 社团不存在       | `clubId` 不存在                                            |
  | 200  | 1404 | 对话不存在       | `conversationId` 不存在或不属于本人                        |
  | 429  | 429  | 今日个人 AI 提问额度已用完，请明天再试 | 当前账号的当日模型调用额度已用完              |
  | 503  | 5000 | AI 功能暂未启用  | 服务端未配置模型密钥                                       |
  | 503  | 5000 | AI 服务暂时不可用 | 模型超时、网络错误、返回非 200 或返回内容为空             |

- 返回 5000 时不保存本次问题，也不新建对话。
- 模型调用可能较慢，前端对本接口使用 70 秒超时。

### 7.4.1 POST /api/ai/chat/stream — 流式问答（7.4 的流式版本）

- 所需角色：登录。请求参数与 7.4 完全相同。权限范围、历史校验、检索、平台数据、提示词和每日额度与 7.4 共用。
- **流开始前**完成鉴权、对话归属、社团范围、AI 是否启用、检索等全部检查，失败仍返回 JSON 信封，错误码与 7.4 相同：401（HTTP 401）、1003、1404、5000／AI 功能暂未启用（HTTP 503）等。没有检索到任何来源时不调用模型，同样返回 JSON：`code` 为 0，`data` 与 7.4 的无命中回答一致（`answer` 为固定语句，`references` 为 `[]`），该轮照常保存并写审计。前端按响应的 `Content-Type` 区分：`application/json` 解信封，`text/event-stream` 读事件流。
- **只有需要调用模型时**才返回 HTTP 200、`Content-Type: text/event-stream; charset=utf-8`，并带 `Cache-Control: no-cache`、`X-Accel-Buffering: no`。事件格式遵循 SSE：`event: <名称>` 与 `data: <单行 JSON>`，以空行结束。

  ```text
  event: status
  data: {"stage":"retrieved","docCount":2,"platformCount":1}

  event: status
  data: {"stage":"generating"}

  event: delta
  data: {"text":"社团例会"}

  : ping

  event: done
  data: {"conversationId":"conv-1","answer":"社团例会每周三举行。","references":[{"type":"document","id":"kb-1","docId":"kb-1","title":"摄影社章程.pdf"}],"truncated":false}
  ```

  | 事件     | `data` 字段                                                             | 说明                                                                                                                                                                         |
  | -------- | ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
  | `status` | `stage`：`retrieved` / `generating`；`retrieved` 另带 `docCount`、`platformCount` | 进度提示。只含阶段和数量。`retrieved`：已确定相关知识库片段数和平台来源数。`generating`：已进入模型生成阶段，等待出字 |
  | `delta`  | `text`                                                                  | 回答的文字增量，按纯文本显示。**任何增量都不含 `引用:[编号]` 行**，也不含模型的思考内容                                                                                       |
  | `done`   | `conversationId`、`answer`、`references`、`truncated`                   | 最终结果，**前端以它为准**：用 `answer` 替换已显示的增量，并显示 `references`。`answer` 和 `references` 的含义与 7.4 相同；`truncated` 为 `true` 表示模型因长度等原因提前结束，回答可能不完整（仍会保存） |
  | `error`  | `code`、`message`                                                       | 流开始后的失败，之后不再有其他事件。额度用完时为 429，模型失败时为 5000，对话被删除时为 1404。消息采用固定业务提示。 |
  | 注释行   | 以 `:` 开头                                                             | 心跳：等待模型出字时每 15 秒发一行 `: ping`，用于防止连接被中间设备判定为空闲；不是事件，客户端忽略                                                                            |

- **引用行的处理**：服务端在最后一行为 `引用:[编号]` 的前提下解析它（规则同 7.4）。流式输出时把可能是引用行的末行先扣下，一旦出现整行符合引用格式的行，从该行起不再发送任何 `delta`（包括它后面的内容），所以增量连起来是 `answer` 的前缀（末尾空白除外）。模型回答“没有相关内容”的固定语句时，`delta` 会照常输出这句话，`done` 中 `references` 为 `[]`。
- **结束原因**：服务端读取模型返回的 `finish_reason`（不记录正文、不入库）。`length` 等非正常结束且已有内容时照常保存，`done.truncated` 为 `true`；内容为空时按模型失败处理（`error`，5000）。`truncated` 不入库，刷新或重新打开对话后不再显示该提示。
- **保存与审计**：回答在流结束后保存，保存对话和写审计各用独立的数据库会话，流式期间不占用数据库连接。每次问答恰好一条审计。
  - 发出 `retrieved` 后、开始调用模型前检查并占用额度。超限时发 `error`（429）并记 `denied`，不会出现 `generating` 或 `delta`，也不会保存该轮。
  - 正常结束：保存一问一答，审计 `ok`。
  - 上游错误、超时（单次读取超时 `LLM_TIMEOUT_SECONDS`，总时长上限 `LLM_STREAM_MAX_SECONDS`，默认 120）、内容为空：不保存任何内容（包括用户这一轮的问题），发 `error` 事件，审计 `error`、`errorCode` 5000。
  - 客户端中途断开（关闭页面、点“停止生成”）：不保存半截回答，也不保存这一轮问题，审计 `error`、`errorCode` **499**（499 = 客户端中断，这是审计表里的内部取值，不会出现在响应中），`promptTokens`、`completionTokens` 为 `null`。上游已完整结束、正在保存时才断开的极短窗口内，回答可能已被保存。
- **用量**：流式响应的 `usage` 取自上游数据块中的 `usage` 字段（智谱文档说明只出现在最后一个数据块）。服务端不发送 `stream_options`；读不到时审计里的 `promptTokens`、`completionTokens` 为 `null`。【待确认】真实模型流式返回的 `usage` 是否存在，需用真实模型手工验证。
- 其余字段含义（`hitCount` 等）与 7.4、7.9 相同。

### 7.5 GET /api/ai/documents/search — 社团文档检索（网页 7「社团文档检索框」，不分页）

- 所需角色：登录
- 请求参数（query）：`keyword`(string, 必填, ≤200)、`clubId`(string, 否)
- 按 7.0 过滤（admin 无额外权限），匹配文档内容或标题。标题按关键词子串匹配，不使用 7.4 问答的模糊标题规则，也不做追问拼接
- 响应示例：同 7.1 的 `data` 数组（按相关度排序，最多 20 条）
- 错误码：HTTP 200／1003 keyword 为空或超长；HTTP 200／1404 社团不存在

#### 7.5.1 GET /api/ai/documents/{document_id}/content — 查看文档正文

- 所需角色为登录用户。`document_id` 取自 7.5 或 7.5.2 的返回结果，服务端按当前可见级别检查该文档和其文字片段，系统管理员也遵守 7.0 的权限规则。
- `data.content` 为按顺序拼接的提取文本，会去掉相邻片段重复的边缘文字。文档可见但没有已保存的文本时，`content` 为空字符串。原文件版式、图片和解析时跳过的纯空白片段无法恢复。
- 成功响应使用 `Cache-Control: private, no-store`。响应示例为 `{ "code": 0, "message": "ok", "data": { "content": "周五例会在学生活动室举行。" } }`。
- 未登录返回 HTTP 401／401。文档不存在、已删除或用户当前无权查看时均返回 HTTP 200／1404，消息为「文档不存在」。

#### 7.5.2 GET /api/ai/documents — 浏览可读文档

- 所需角色为登录用户。按 7.0 返回当前账号有权查看的未删除文档，系统管理员沿用同一范围。
- 查询参数为 `clubId`（可选，最多 36 个字符）、`page`（从 1 开始，默认 1）、`pageSize`（1–100，默认 10）。
- `data` 使用标准分页结构 `{ list, total, page, pageSize }`，每条文档的元数据同 7.1，按上传时间倒序，同一时间按文档 ID 升序。需要正文时调用 7.5.1。成功响应使用 `Cache-Control: private, no-store`。
- 未登录返回 HTTP 401／401，参数非法返回 HTTP 200／1003，指定社团不存在时返回 HTTP 200／1404。

### 7.6 GET /api/ai/conversations — 我的对话列表（分页）

- 所需角色：登录（只返回本人对话）
- 请求参数（query）：`page`、`pageSize`
- 按最近更新时间倒序；`list` 元素：

  ```json
  {
    "id": "conv-1",
    "title": "例会什么时候举行？",
    "clubId": null,
    "createdAt": "2026-12-05T02:00:00.000Z",
    "updatedAt": "2026-12-05T02:01:00.000Z"
  }
  ```

- `title` 取首个问题的前 30 个字符。

### 7.7 GET /api/ai/conversations/{id} — 对话详情

- 所需角色：登录（仅创建者）
- `data` 为 7.6 的元素加 `messages` 数组（按发送顺序）：

  ```json
  {
    "id": "msg-2",
    "role": "assistant",
    "content": "社团例会每周三 19:00 举行。",
    "references": [
      { "type": "document", "id": "kb-1", "docId": "kb-1", "title": "摄影社章程.pdf" }
    ],
    "createdAt": "2026-12-05T02:01:00.000Z"
  }
  ```

- 本人可继续查看历史回答原文，即使之后失去了某份引用文档的权限。
- 错误码：HTTP 200／1404 对话不存在或不属于本人

### 7.8 DELETE /api/ai/conversations/{id} — 删除对话

- 所需角色：登录（仅创建者）
- 对话与消息一并删除
- 响应示例：`{ "code": 0, "message": "ok", "data": null }`
- 错误码：HTTP 200／1404 对话不存在或不属于本人

### 7.9 GET /api/admin/ai/audit-logs — AI 调用审计日志（分页）

- 所需角色：admin（其他角色 HTTP 403／403）
- 请求参数（query）：`userId`、`clubId`、`action`、`status`、`from`、`to`（ISO 8601 含时区，闭区间）、`page`、`pageSize`，均为可选
- 按记录时间倒序；`list` 元素：

  ```json
  {
    "id": "log-1",
    "userId": "u-student",
    "clubId": "c-1",
    "conversationId": "conv-1",
    "action": "chat",
    "status": "ok",
    "errorCode": null,
    "hitCount": 2,
    "refDocIds": ["kb-1"],
    "questionLength": 12,
    "model": "example-model",
    "latencyMs": 830,
    "promptTokens": 420,
    "completionTokens": 96,
    "createdAt": "2026-12-05T02:01:00.000Z"
  }
  ```

- `clubId`、`conversationId`、`errorCode`、`model`、`promptTokens`、`completionTokens` 可为 `null`；与提问无关的操作 `questionLength` 为 `0`。
- `errorCode`：5000 表示 AI 服务不可用或未启用；**499 表示客户端中断**（流式问答中途断开，见 7.4.1；审计页显示为文字“客户端中断”）；其余与对应接口的错误码相同。
- `hitCount` 对问答表示**送入模型的来源总数**（知识库片段数 + 平台来源数；文档检索操作为命中的文档数，AI 活动解析与兴趣推荐的模型调用也记为 search，hitCount 为 0）。含义自加入平台数据起有变化，此前只统计知识库片段。`refDocIds` 仍只记录知识库文档 id，不记录平台来源的 id 与标题。
- 只记录元数据，不包含问题、回答、模型思考内容、片段或文档正文、密钥、请求头。
- 记录只追加，不提供修改或删除接口。
- 错误码：1003 筛选参数非法
- 【待确认】社团管理者能否查看本社团审计（当前不能）；审计记录保留期（当前不自动清理）。

### 7.10 已知限制

- **标题检索与追问拼接是启发式规则。**
  - **标题匹配**最多取调用者可访问的 1000 份文档（按新到旧），更早的文档不参与标题匹配（正文检索不受此限）。标题里的**泛词**——社团、资料、说明、通知、文档、文件、内容、信息、公告、介绍、简介——和可见级别词（公开、会员、成员、骨干、管理者）只当分隔符，标题只剩这些词时没有核心词，不会被标题命中；表写在 `backend/app/retrieval.py`，不在表里的常见词（如“章程”“须知”）仍会作为核心词参与匹配。核心词只有 2 个字符时也能命中（如“例会通知”的“例会”），问题里出现这两个字就会带出该文档。
  - **标题片段上限**：标题命中的片段至多 `KB_TOP_K`−1 个（默认 3 时最多 2 个，取最佳命中文档的开头片段），至少留一个位置给全文结果；`KB_TOP_K` 为 1 时不取标题片段。每次至多 2 个文档、每个文档至多 2 个片段。
  - **追问拼接**的阈值 15 个字符（`KB_FOLLOWUP_MAX_CHARS`）和 200 字符总长上限是经验值：只有上一轮助手消息有来源时才拼接；拼接可能把无关的上一轮问题带进检索，话题切换时应新建对话；超过阈值的追问不拼接。
- **流式问答的限制。** 同时进行的流式连接数暂无单独上限，每日额度见 7.4。前端在 45 秒内收不到任何数据（含心跳）时判定超时。如果反向代理或隧道缓冲响应，结果会在结束时一次性显示。流式 `usage` 待用真实模型确认（见 7.4.1）。
- **历史截断后需新建对话。** 对话中某一轮曾送入模型的文档（可能多于界面显示的引用）对本人不再可见（退出社团、级别降低）或被删除、曾送入的活动被下架或删除、曾送入的社团不存在后，从该轮起的全部轮次，包括之后在同一对话中新提的问题和回答，都不再作为历史发给模型。该对话仍可继续提问，但模型看不到该轮及之后的上下文；需要连续追问时应新建对话。社团删除一份公开文档也会触发。因权限变化触发的截断在权限恢复后解除；因文档删除触发的不会解除。
- **GB18030 回退可能入库乱码。** txt / md 在 UTF-8 解码失败后按 GB18030 解码，而许多并非 GB18030 的字节序列（如部分损坏的 UTF-8 或其他单字节编码的文件）也能被解出，此时不会返回 1003，而是以乱码文本入库。上传后如发现检索不到应有内容，应删除该文档并以 UTF-8 保存后重新上传。

---

## 8. 消息与通知（Xmind 网页 6）

### 8.1 GET /api/notifications — 通知列表（分页）

- 所需角色：登录（只返回本人相关通知）
- 请求参数（query）

  | 字段            | 类型    | 必填 | 说明                                                                       |
  | --------------- | ------- | ---- | -------------------------------------------------------------------------- |
  | type            | string  | 否   | `application`(入社申请审核) / `activity`(活动上新) / `venue`(场地预约审批) |
  | read            | boolean | 否   | 只查已读 / 未读                                                            |
  | page / pageSize | number  | 否   | 分页                                                                       |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "list": [
        {
          "id": "nt-1",
          "type": "application",
          "title": "入社申请待审核",
          "content": "王小明 提交了摄影社入社申请，请及时处理。",
          "read": false,
          "createdAt": "2026-10-12T02:00:00.000Z",
          "link": "/admin"
        }
      ],
      "total": 4,
      "page": 1,
      "pageSize": 10
    }
  }
  ```

### 8.2 GET /api/notifications/unread-count — 未读通知数（不分页）

- 所需角色：登录
- 请求参数：无
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": 2 }
  ```

- 用途：顶部导航铃铛角标

### 8.3 PUT /api/notifications/{id}/read — 标记单条已读

- 所需角色：登录（本人）
- 请求参数：无
- 响应示例：返回更新后的通知对象（`read: true`）
- 错误码：1404 通知不存在

### 8.4 PUT /api/notifications/read-all — 全部标记已读

- 所需角色：登录（本人）
- 请求参数：无
- 响应示例

  ```json
  { "code": 0, "message": "ok", "data": { "updated": 2 } }
  ```

---

## 9. 搜索（Xmind 网页 8）

### AI 活动搜索

- 登录用户提交 `POST /api/ai/activity-search/interpret`，例如 `{"question":"本周末的比赛","filters":{}}`。成功返回 `{filters,notice}`。完整条件可含 keyword、category、activityType 和北京时间 start/end（无时区的 ISO 日期时间，按开始时间左闭右开筛选）。追问传回当前条件，无法表达的限制在 notice 提示。
- `POST /api/ai/activity-search/results` 同样需登录，请求 `{filters,page?,pageSize?}`，每页默认 10、最大 50，返回分页的公开活动，每项含 id、title、clubName、location、startTime、endTime。改条件、翻页只查数据库；语言解析与问答共用个人每日模型额度。模型不可用返回 503/5000，超额返回 429，无效输入返回 1003。

### AI 兴趣推荐

登录后 `POST /api/ai/club-recommendations`，请求 `{"question":"喜欢摄影，想参加最近有活动的社团"}`。每次解析占一个模型额度。仅向模型发送本次描述，后端根据 interests、avoid 和 upcoming 匹配社团公开字段与未来 30 天内已发布活动，按命中的不同兴趣数返回至多三个社团，同分按 ID 排序。返回 `{clubs,preferences}`；每个社团含 id、name、reasons（interest、field、quote）及 activity（最近活动或 null）。preferences.questions 为需进一步核实的条件。登录、超额、模型和参数错误同活动搜索。

### 9.1 GET /api/search — 综合搜索（分页）

- 所需角色：公开
- 请求参数（query）

  | 字段                | 类型   | 必填 | 说明                                           |
  | ------------------- | ------ | ---- | ---------------------------------------------- |
  | keyword             | string | 是   | 去除首尾空白后 1–200 字，匹配社团与活动        |
  | type                | string | 否   | `club` \| `activity`，限定结果类型（高级筛选） |
  | category            | string | 否   | 社团分类（高级筛选）                           |
  | activityType        | string | 否   | 活动类型（高级筛选）                           |
  | startDate / endDate | string | 否   | 活动时间范围，`YYYY-MM-DD`                     |
  | page / pageSize     | number | 否   | 分页                                           |

- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "list": [
        { "type": "club", "id": "c-1", "title": "摄影社", "subtitle": "用镜头记录校园瞬间……" },
        {
          "type": "activity",
          "id": "a-1",
          "title": "秋日校园摄影大赛",
          "subtitle": "摄影社 · 比赛"
        }
      ],
      "total": 2,
      "page": 1,
      "pageSize": 10
    }
  }
  ```

- 社团匹配名称、简介和标签；活动匹配标题和描述，仅返回公开可见的活动。社团分类筛选也作用于活动所属社团。活动类型和日期只筛选活动，日期按北京时间的活动开始日计算，包含两端。
- 结果先列社团再列活动，各类型按 ID 升序；`pageSize` 最大 100。
- 错误码：1003 关键词为空或超长、筛选或日期参数无效。
- 副作用：有登录身份时写入该账户的搜索历史（同一关键词去重，更新最近搜索时间）。普通检索不调用模型。

### 9.2 GET /api/search/history — 搜索历史（不分页）

- 所需角色：登录，仅返回本人记录，按最近搜索时间倒序。
- 请求参数：`limit`(number, 否, 默认 10，最大 100)
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": [{ "id": "sh-1", "keyword": "摄影", "searchedAt": "2026-10-12T02:00:00.000Z" }]
  }
  ```

### 9.3 DELETE /api/search/history/{id} — 删除单条搜索历史

- 所需角色：登录（本人）
- 请求参数：无
- 响应示例：`{ "code": 0, "message": "ok", "data": null }`
- 错误码：1404 历史记录不存在

### 9.4 DELETE /api/search/history — 清空搜索历史

- 所需角色：登录（本人）
- 请求参数：无
- 响应示例：`{ "code": 0, "message": "ok", "data": null }`

---

## 10. 连通性测试

### 10.1 GET /api/test/hello — 前后端连通性测试

- 所需角色：公开
- 请求参数：无
- 响应示例

  ```json
  {
    "code": 0,
    "message": "ok",
    "data": {
      "message": "hello world",
      "source": "server",
      "serverTime": "2026-10-13T02:00:00.000Z"
    }
  }
  ```

- 说明：前端页面 `/test/hello` 展示 `hello world` 与该接口返回值。mock 模式下 `source` 为 `mock`，真实模式下后端返回 `server`。这是联调时的第一个验证接口。

---

## 11. 前端调用映射与实现状态

### 11.1 接口 → 前端 API 模块映射

| 模块            | 前端文件                  | mock handler                    | 覆盖接口 |
| --------------- | ------------------------- | ------------------------------- | -------- |
| 认证            | `frontend/src/api/auth.ts`         | `frontend/src/mock/handlers/auth.ts`     | 2.1–2.5  |
| 用户 / 个人中心 | `frontend/src/api/user.ts`         | `frontend/src/mock/handlers/user.ts`     | 3.1–3.6  |
| 社团            | `frontend/src/api/club.ts`         | `frontend/src/mock/handlers/club.ts`     | 4.1–4.11 |
| 活动            | `frontend/src/api/activity.ts`     | `frontend/src/mock/handlers/activity.ts` | 5.1–5.10 |
| 场地物资        | `frontend/src/api/venue.ts`        | `frontend/src/mock/handlers/misc.ts`     | 6.1–6.4  |
| 知识库          | `frontend/src/api/kb.ts`           | `frontend/src/mock/handlers/ai.ts`       | 7.1–7.3  |
| AI 问答         | `frontend/src/api/ai.ts`           | `frontend/src/mock/handlers/ai.ts`       | 7.4–7.8  |
| AI 审计         | `frontend/src/api/audit.ts`        | `frontend/src/mock/handlers/ai.ts`       | 7.9      |
| 消息通知        | `frontend/src/api/notification.ts` | `frontend/src/mock/handlers/misc.ts`     | 8.1–8.4  |
| 搜索            | `frontend/src/api/search.ts`       | `frontend/src/mock/handlers/misc.ts`     | 9.1–9.4  |
| 连通性测试      | `frontend/src/api/test.ts`         | `frontend/src/mock/handlers/misc.ts`     | 10.1     |
| 图片上传        | `frontend/src/api/upload.ts`       | —（仅真实后端，mock 直接存 data URL）     | 4.13–4.14 |
| 管理员          | `frontend/src/api/admin.ts`        | `frontend/src/mock/handlers/admin.ts`    | 12.1–12.5 |

### 11.2 mock 与真实后端覆盖情况

- **mock**：按 `frontend/src/mock/handlers/` 注册的路由运行，供前端独立演示；演示数据以本地内存为主，不能作为数据库和真实权限的验收依据。
- **真实后端**：`backend/` 实现 2.1–2.3、2.5，3.1–3.6，4.1–4.14，5.1–5.10，6.1–6.4，7.1–7.9，8.1–8.4，9.1–9.4，10.1，12.1–12.5。2.4 尚未实现，真实模式请求该接口会返回 404 统一错误结构。
- **页面**：首页、登录注册、社团广场、社团详情、申请入社、活动详情、个人中心、社团管理后台五个分区（资料 / 活动 / 招新审核 / 成员 / 场地物资预约）、综合搜索与连通性测试已有界面。另有系统管理员账号管理、社长任命与本人改密页面；AI 问答页与浮窗、知识库管理、AI 审计页已有界面；消息通知页状态见 frontend/README.md。
- 上传类接口（7.1）两种模式都提交 `multipart/form-data`；mock 只读取文件名与大小，不解析内容，问答回答为固定演示文本。

### 11.3 后端联调清单

1. 后端按本契约实现 `10.1`，前端把 `VITE_USE_MOCK` 改为 `false`，打开 `/test/hello` 应显示 `source: "server"`。
2. 依次联调：登录（2.1）→ 社团列表（4.1）→ 社团详情（4.4）→ 活动（5.x）→ 其余模块。
3. 后端需保证：信封结构、分页结构、字段名 camelCase、角色枚举值、错误码语义与本文档一致；前端不做字段兼容适配。
4. 若后端字段确需调整，先改本文档与 `frontend/src/types`，再改 mock 与页面，避免三处不一致。

---

## 12. 管理员账号与社长管理

以下 5 个接口仅 `admin` 可访问，未登录返回 HTTP 401，学生或社长返回 HTTP 403。管理员账号不作为被管理对象，学号、角色及社团归属不能通过账号资料编辑接口修改。密码由本人通过 3.3 修改，无管理员重置或查看密码接口。姓名、邮箱编辑不修改学籍白名单。

### 12.1 GET /api/admin/users — 学生账号列表

- query：`keyword`（姓名／学号／邮箱，最多200字）、`role`（student / clubAdmin）、`isActive`（boolean）、`page`（默认1）、`pageSize`（默认10，上限100）。
- `data` 为 `{ list, total, page, pageSize }`；按创建时间倒序、ID排序，列表不包含管理员。
- 列表项为现有 UserInfo，加 `isActive: boolean`、`createdAt: string`。不返回密码哈希或 Token。

### 12.2 PUT /api/admin/users/{userId} — 修改姓名／邮箱

- body：`{ "name": "林晓", "email": "linxiao@campus.edu.cn" }`，可只传其中一个，至少一个，不能传 null 或其他字段。
- 姓名长度1–100；邮箱最长254、格式校验并转小写。重复邮箱返回1004；错误参数返回1003；目标不存在返回HTTP404／1404；管理员对象返回HTTP403／403。
- `data` 返回更新后的账号列表项。

### 12.3 PUT /api/admin/users/{userId}/status — 启用／禁用

- body：`{ "isActive": false }`，必须是 JSON boolean。
- `data` 返回更新后的账号列表项。停用撤销其全部会话，禁用后的登录返回HTTP403／1006，旧会话返回HTTP401；重新启用不恢复旧 Token。
- 在任社长必须先交接，直接停用返回HTTP409／1409。保留成员、申请、报名、通知等业务记录；管理员账号不能停用。

### 12.4 GET /api/admin/clubs — 社团及社长列表

- query：`keyword`（社团名称，最多200字）、`page`、`pageSize`，默认及上限同12.1。
- `data` 为分页对象；列表项：`{ id, name, category, president }`，社长为 `{ id, name, studentNo }`，尚未任命时为 `null`。

### 12.5 PUT /api/admin/clubs/{clubId}/president — 任命／更换社长

```json
{ "userId": "u-student", "expectedPresidentId": "u-club" }
```

- 两个字段均必填，ID长度1–36；首次任命 `expectedPresidentId` 为 `null`。
- `data` 返回12.4的社团列表项。候选人为启用的非管理员账号，且不能正在管理其他社团；缺失对象返回HTTP404／1404，不合格候选人返回HTTP409／1409，管理员对象返回HTTP403／403。
- 预期社长不一致返回HTTP409／1410，前端刷新数据后重新选择；重复任命当前社长为无变化操作，不撤销新会话或重复添加成员。
- 同一事务和行锁内，旧社长变为普通学生及普通成员，新社长的账号归属和成员角色变为社团所有者。未入社者自动加入；存在待审核申请时同步通过并生成 `application` 审核结果通知。撤销新旧社长的全部会话，交接后重新登录。
- 数据库约束保证一个社团最多一个社长，社长必须有社团归属，普通学生与系统管理员没有管理社团归属。

### 知识库资料维护

上传接口可传 replaceId 和对应 clubId，以新 ID 原子替换同社团文档，继承提交时的可见级别，解析失败保留旧版。旧引用重新打开返回 1404。社长限本人管理社团，系统管理员可管理全站。PUT /api/kb/documents/{id}/visibility 接收 FormData 的 visibility，返回更新的文档元数据，一并更新片段权限。

文档引用可附带 chunkIndex，来自模型明确引用的首个文档片段。正文接口接受可选 chunkIndex，重新校验权限后返回 content 和可选 highlight（UTF-16 起止偏移，左闭右开）。旧引用和未标注片段的回答仍可打开全文。

### 个人 AI 余额
GET /api/ai/quota（登录）返回本人北京时间当日的 limit、used、remaining 与 resetsAt（UTC 时间）。读取余额、手动筛选及翻页不扣次。问答、活动解析、推荐及调用模型的比较共享计数。

### 推荐社团的追问比较
登录后 POST /api/ai/club-comparison，提交 {clubIds,question,previous?}，选择 2–3 个不同社团。模型仅从问题和前次条件解析 days（1–365）、fields、note，扣一次个人模型额度；返回 {criteria,clubs}，每个候选列出所问维度的公开简介、时间窗口内已发布活动数量和最早三条活动、有效招新帖。详情可核对，社团不存在返回 1404。
