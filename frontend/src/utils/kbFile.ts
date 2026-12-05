import { KB_EXTENSIONS, KB_MAX_FILE_BYTES } from '@/utils/constants'

/**
 * 上传前在前端检查文件，返回错误提示；通过时返回空串。
 * 超限请求会被服务器提前断开，浏览器可能只报网络错误，因此不能依赖后端的拒绝提示。
 */
export function checkKbFile(file: { name: string; size: number }): string {
  const name = file.name.toLowerCase()
  if (!KB_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return '仅支持 pdf、docx、md、txt 文件'
  }
  if (file.size === 0) {
    return '文件不能为空'
  }
  if (file.size > KB_MAX_FILE_BYTES) {
    return '文件不能超过 10 MB'
  }
  return ''
}
