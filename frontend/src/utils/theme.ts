export type ThemeMode = 'light' | 'dark'

const THEME_KEY = 'campus-club-theme'

/** 读取本地保存的主题，默认浅色 */
export function getStoredTheme(): ThemeMode {
  return localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'
}

/** 应用主题：切换 html.dark 类（Element Plus 与业务变量共用），并持久化 */
export function applyTheme(mode: ThemeMode): void {
  document.documentElement.classList.toggle('dark', mode === 'dark')
  localStorage.setItem(THEME_KEY, mode)
}

/** 切换主题，返回切换后的模式 */
export function toggleTheme(current: ThemeMode): ThemeMode {
  const next: ThemeMode = current === 'dark' ? 'light' : 'dark'
  applyTheme(next)
  return next
}
