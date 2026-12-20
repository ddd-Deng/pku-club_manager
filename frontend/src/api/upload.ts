import { request } from './request'

/** 上传图片（社团头像 / 背景图），返回可访问的相对地址（如 /api/uploads/xxx.png） */
export async function uploadImage(file: File | Blob, filename: string): Promise<{ url: string }> {
  const form = new FormData()
  form.append('file', file, filename)
  return request<{ url: string }>({ method: 'POST', url: '/api/uploads/image', data: form })
}
