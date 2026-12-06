import { AI_AUDIT_ERROR_CODE_LABELS } from './constants'

/** 把 ISO 时间格式化为 YYYY-MM-DD */
export function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** 把 ISO 时间格式化为 YYYY-MM-DD HH:mm */
export function formatDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const hour = `${date.getHours()}`.padStart(2, '0')
  const minute = `${date.getMinutes()}`.padStart(2, '0')
  return `${formatDate(value)} ${hour}:${minute}`
}

/** 审计列表的错误码：有固定含义的显示文字，没有错误码显示“—”，其余显示数字 */
export function formatAuditErrorCode(code: number | null): string | number {
  if (code === null) return '—'
  return AI_AUDIT_ERROR_CODE_LABELS[code] ?? code
}
