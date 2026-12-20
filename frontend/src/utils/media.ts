/** 判断字符串是否为图片地址（http/https、data 图片或服务端相对路径），用于区分 emoji 与图片 */
export function isImageUrl(value: string): boolean {
  return /^(https?:\/\/|data:image\/|\/)/i.test(value.trim())
}

/** 服务端返回的相对路径（如 /api/uploads/...）在本地开发时补上后端地址；生产同源时保持原样 */
export function resolveImageSrc(value: string): string {
  const trimmed = value.trim()
  if (trimmed.startsWith('/')) {
    return `${import.meta.env.VITE_API_BASE_URL ?? ''}${trimmed}`
  }
  return trimmed
}
