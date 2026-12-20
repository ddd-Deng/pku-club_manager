/**
 * 项目内使用的 Noto 彩色图标，按需逐个引入（避免全量注册拖慢加载）。
 *
 * 想加新图标：
 * 1. 打开 https://icones.js.org/collection/noto 搜索并复制图标名（如 seedling）；
 * 2. `import xxx from '@iconify-icons/noto/<图标名>'`；
 * 3. 加进下方 ICONS，然后页面里用 `<Icon :icon="ICONS.xxx" />`（Icon 来自 '@iconify/vue'）。
 */
import artistPalette from '@iconify-icons/noto/artist-palette'
import books from '@iconify-icons/noto/books'
import calendar from '@iconify-icons/noto/calendar'
import camera from '@iconify-icons/noto/camera'
import fire from '@iconify-icons/noto/fire'
import guitar from '@iconify-icons/noto/guitar'
import handshake from '@iconify-icons/noto/handshake'
import herb from '@iconify-icons/noto/herb'
import megaphone from '@iconify-icons/noto/megaphone'
import partyPopper from '@iconify-icons/noto/party-popper'
import seedling from '@iconify-icons/noto/seedling'
import soccerBall from '@iconify-icons/noto/soccer-ball'

export const ICONS = {
  seedling,
  fire,
  camera,
  guitar,
  soccerBall,
  handshake,
  herb,
  partyPopper,
  artistPalette,
  books,
  megaphone,
  calendar
}
