import type { ActivityStatus } from '@/types/activity'
import type { AiAuditAction, AiAuditStatus, KbVisibility } from '@/types/ai'
import type { ApplicationStatus, ClubRelation } from '@/types/club'
import type { Role } from '@/types/common'
import type { NotificationType } from '@/types/notification'

/** localStorage 中 token 的键名 */
export const TOKEN_STORAGE_KEY = 'campus_club_token'

/** localStorage 中搜索历史的键名 */
export const SEARCH_HISTORY_STORAGE_KEY = 'campus_club_search_history'

/** 角色枚举与中文名 */
export const ROLE_LABELS: Record<Role, string> = {
  student: '学生',
  clubAdmin: '社长',
  admin: '系统管理员'
}

/** 社团分类（与 UI 稿筛选项一致） */
export const CLUB_CATEGORIES = ['学术科技', '文化艺术', '体育竞技', '志愿服务'] as const

/** 分类 → 主题色变量（与 variables.css 分类色对应） */
const CATEGORY_COLOR_VARS: Record<string, string> = {
  学术科技: 'var(--app-cat-tech)',
  文化艺术: 'var(--app-cat-art)',
  体育竞技: 'var(--app-cat-sport)',
  志愿服务: 'var(--app-cat-volunteer)'
}

/** 取分类点缀色，未匹配时回退品牌主色 */
export function categoryColor(category: string): string {
  return CATEGORY_COLOR_VARS[category] ?? 'var(--app-color-primary)'
}

/** 活动类型 → 主题色变量 */
const ACTIVITY_TYPE_COLOR_VARS: Record<string, string> = {
  讲座: 'var(--app-cat-tech)',
  比赛: 'var(--app-cat-sport)',
  演出: 'var(--app-cat-art)',
  实践: 'var(--app-cat-volunteer)',
  志愿活动: 'var(--app-cat-volunteer)'
}

/** 取活动类型点缀色，未匹配时回退品牌主色 */
export function activityTypeColor(type: string): string {
  return ACTIVITY_TYPE_COLOR_VARS[type] ?? 'var(--app-color-primary)'
}

/** 社团分类联合类型 */
export type ClubCategory = (typeof CLUB_CATEGORIES)[number]

export const ACTIVITY_TYPES = ['讲座', '比赛', '演出', '实践', '志愿活动'] as const
export const PUBLIC_ACTIVITY_STATUSES: readonly ActivityStatus[] = ['published', 'finished']

/** 分页默认值 */
export const DEFAULT_PAGE_SIZE = 8

/** 入社申请状态中文名 */
export const APPLICATION_STATUS_LABELS: Record<ApplicationStatus, string> = {
  pending: '待审核',
  approved: '已通过',
  rejected: '已拒绝'
}

/** 我与社团的关系中文名（社团详情 myStatus） */
export const CLUB_RELATION_LABELS: Record<ClubRelation, string> = {
  none: '未申请',
  pending: '申请审核中',
  approved: '已通过',
  rejected: '已拒绝',
  member: '已是成员'
}

/** 通知类型中文名 */
export const NOTIFICATION_TYPE_LABELS: Record<NotificationType, string> = {
  application: '入社申请',
  activity: '活动上新',
  venue: '场地反馈'
}

/** 活动状态中文名 */
export const ACTIVITY_STATUS_LABELS: Record<ActivityStatus, string> = {
  draft: '草稿',
  published: '已发布',
  unpublished: '已下架',
  finished: '已结束'
}

/** 知识库可见级别中文名（按级别从低到高） */
export const KB_VISIBILITY_LABELS: Record<KbVisibility, string> = {
  public: '所有登录用户',
  member: '本社团成员及以上',
  officer: '本社团骨干及以上',
  manager: '仅管理者'
}

/** 知识库上传限制，与 docs/api.md 7.1 一致 */
export const KB_EXTENSIONS = ['.pdf', '.docx', '.md', '.txt'] as const
export const KB_MAX_FILE_BYTES = 10 * 1024 * 1024

/** 上传区域的隐私提示 */
export const KB_PRIVACY_NOTICE =
  '请勿上传包含学生个人敏感信息（身份证号、手机号、成绩等）的文件；资料会被切片存入数据库，提问时相关片段会发送给第三方模型服务'

/** 提问字数上限，与 docs/api.md 7.4 一致 */
export const AI_QUESTION_MAX_LENGTH = 500
export const AI_DAILY_CHAT_LIMIT_MESSAGE = '今日个人 AI 提问额度已用完，请明天再试'

/** AI 审计动作与结果中文名 */
export const AI_AUDIT_ACTION_LABELS: Record<AiAuditAction, string> = {
  chat: '问答',
  search: '资料检索与 AI 发现',
  kb_upload: '上传文档',
  kb_delete: '删除文档',
  conversation_delete: '删除对话'
}

export const AI_AUDIT_STATUS_LABELS: Record<AiAuditStatus, string> = {
  ok: '成功',
  no_hit: '无命中',
  denied: '已拒绝',
  error: '异常'
}

/** 审计错误码的常用含义 */
export const AI_AUDIT_ERROR_CODE_LABELS: Record<number, string> = {
  429: '个人提问额度已用完',
  499: '客户端中断'
}
