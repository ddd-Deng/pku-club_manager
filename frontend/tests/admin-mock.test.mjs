import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'
import test from 'node:test'

// Use Vite's installed esbuild; no additional test dependency or browser state.
const require = createRequire(import.meta.url)
const { build } = require('esbuild')
const directory = fileURLToPath(new URL('../', import.meta.url))
const compiled = await build({
  stdin: {
    contents: `export { mockDb } from './src/mock/db';
    export { findRoute } from './src/mock/registry';
    export { dispatchMock } from './src/mock';
    export { setToken } from './src/utils/storage';`,
    resolveDir: directory,
    loader: 'ts'
  },
  bundle: true,
  write: false,
  platform: 'node',
  format: 'cjs',
  alias: { '@': `${directory}src` },
  define: { 'import.meta.env.VITE_USE_MOCK': '"true"' }
})

function setup(storage = new Map()) {
  const module = { exports: {} }
  vm.runInNewContext(compiled.outputFiles[0].text, {
    module,
    exports: module.exports,
    crypto: webcrypto,
    setTimeout,
    clearTimeout,
    localStorage: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: (key) => storage.delete(key)
    }
  })
  const { mockDb, findRoute, dispatchMock, setToken } = module.exports
  function call(method, url, token = '', data = {}, params = {}) {
    const matched = findRoute(method, url)
    assert.ok(matched, url)
    return matched.handler({
      method,
      url,
      params,
      data,
      pathParams: matched.pathParams,
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    })
  }
  function login(account) {
    return call('POST', '/api/auth/login', '', { account, password: '123456' }).token
  }
  return { mockDb, call, login, dispatchMock, setToken }
}

test('venue approval lists reservations, records decisions, warns the applicant and releases rejected slots', () => {
  const { call, login, mockDb } = setup()
  const admin = login('admin')
  const owner = login('2021002')
  const student = login('2024001')
  const path = '/api/venue-reservations'
  const seeded = mockDb.reservations[0]
  const venue = mockDb.venues.find((item) => item.id === seeded.venueId)
  const occupied = venue.slots.find(
    (slot) => slot.date === seeded.date && slot.timeSlot === seeded.timeSlot
  )
  const free = venue.slots.find((slot) => slot.available)
  const payload = {
    venueId: venue.id,
    date: free.date,
    timeSlot: free.timeSlot,
    purpose: '测试预约'
  }

  assert.throws(() => call('GET', path, student), { code: 403 })
  assert.throws(() => call('POST', path, admin, payload), { code: 403 })
  const created = call('POST', path, owner, payload)
  assert.equal(call('GET', path, admin, {}, { status: 'pending', pageSize: 1 }).total, 2)
  assert.equal(
    call('GET', path, admin, {}, { status: 'pending', pageSize: 1, page: 2 }).list.length,
    1
  )
  assert.equal(call('GET', path, admin, {}, { clubId: 'c-2' }).total, 0)
  assert.throws(() => call('PUT', `${path}/${seeded.id}`, owner, { action: 'approve' }), {
    code: 403
  })
  assert.throws(
    () =>
      call('PUT', `${path}/${seeded.id}`, admin, { action: 'approve', comment: '字'.repeat(501) }),
    { code: 1003 }
  )

  const rejected = call('PUT', `${path}/${seeded.id}`, admin, {
    action: 'reject',
    comment: '时间冲突'
  })
  assert.equal(rejected.status, 'rejected')
  assert.equal(rejected.comment, '时间冲突')
  assert.ok(rejected.reviewedAt)
  assert.equal(occupied.available, true)
  const approved = call('PUT', `${path}/${created.id}`, admin, {
    action: 'approve',
    comment: '同意使用'
  })
  assert.equal(approved.status, 'approved')
  assert.equal(free.available, false)
  assert.equal(call('GET', path, admin, {}, { status: 'pending' }).total, 0)
  assert.equal(call('GET', path, owner, {}, { status: 'approved' }).list[0].comment, '同意使用')
  assert.equal(call('GET', path, owner, {}, { status: 'rejected' }).list[0].comment, '时间冲突')
  assert.throws(() => call('PUT', `${path}/${created.id}`, admin, { action: 'reject' }), {
    code: 1410
  })
  assert.equal(
    mockDb.notifications.filter(
      (item) => item.type === 'venue' && item.userId === 'u-club' && !item.read
    ).length,
    2
  )
})

test('activity ranking uses recent registrations and deduplicated search visits', () => {
  const { call, mockDb, login } = setup()
  const token = login('2024001')
  const item = mockDb.activities.find((a) => a.id === 'a-1')
  item.startTime = new Date(Date.now() + 86400000).toISOString()
  item.status = 'published'
  const view = (fromSearch) => call('POST', '/api/activities/a-1/view', token, { fromSearch })
  const top = () => call('GET', '/api/activities/trending', '', {}, { limit: 1 })[0]
  assert.equal(top().heatScore, 10)
  view(false)
  view(false)
  assert.equal(top().heatScore, 11)
  view(true)
  view(true)
  view(false)
  assert.equal(top().heatScore, 13)
  mockDb.registrations[0].createdAt = new Date(Date.now() - 73 * 3600000).toISOString()
  assert.equal(top().heatScore, 3)
  item.status = 'unpublished'
  assert.notEqual(top()?.id, item.id)
})

test('public search filters activities by club category and Beijing dates before paging', () => {
  const { call, mockDb, login } = setup()
  const activity = mockDb.activities[0]
  const club = mockDb.clubs.find((item) => item.id === activity.clubId)
  club.description = '搜索联调'
  Object.assign(activity, {
    title: '搜索联调',
    status: 'finished',
    startTime: '2030-01-01T16:30:00Z'
  })
  mockDb.activities.push({ ...activity, id: 'hidden-demo', status: 'unpublished' })
  const result = call(
    'GET',
    '/api/search',
    login('admin'),
    {},
    { keyword: '搜索联调', page: 2, pageSize: 1 }
  )
  assert.equal(result.total, 2)
  assert.equal(result.list[0].id, activity.id)
  const params = {
    keyword: '搜索联调',
    type: 'activity',
    activityType: activity.type,
    category: club.category
  }
  assert.equal(
    call(
      'GET',
      '/api/search',
      '',
      {},
      { ...params, startDate: '2030-01-02', endDate: '2030-01-02' }
    ).total,
    1
  )
  assert.equal(call('GET', '/api/search', '', {}, { ...params, endDate: '2030-01-01' }).total, 0)
  assert.throws(() => call('GET', '/api/search', '', {}, { ...params, startDate: '2030-02-30' }), {
    code: 1003
  })
})

test('search history is authenticated and limited to the account that searched', () => {
  const { call, login } = setup()
  const student = login('2024001')
  const admin = login('admin')
  const search = (token, keyword) => call('GET', '/api/search', token, {}, { keyword })
  const history = (token) => call('GET', '/api/search/history', token)
  search('', '游客查询')
  assert.equal(history(student).length, 0)
  search(student, '  学生查询  ')
  const { id } = history(student)[0]
  search(student, '学生查询')
  assert.equal(history(student).length, 1)
  assert.equal(history(student)[0].id, id)
  assert.equal(history(student)[0].keyword, '学生查询')
  assert.equal(history(admin).length, 0)
  assert.throws(() => call('DELETE', `/api/search/history/${id}`, admin), { code: 1404 })
  search(admin, '管理员查询')
  call('DELETE', '/api/search/history', admin)
  assert.equal(history(admin).length, 0)
  assert.equal(history(student).length, 1)
  assert.throws(() => history(''), { code: 401 })
})

test('a search in flight stays associated with the account that submitted it', async () => {
  const { call, login, dispatchMock, setToken } = setup()
  const student = login('2024001')
  const admin = login('admin')
  setToken(student)
  const pending = dispatchMock({
    method: 'GET',
    url: '/api/search',
    params: { keyword: '学生查询' }
  })
  setToken(admin)
  assert.equal((await pending).code, 0)
  assert.equal(call('GET', '/api/search/history', admin).length, 0)
  assert.equal(call('GET', '/api/search/history', student)[0].keyword, '学生查询')
})

test('separate tabs read fresh history and can only mutate their own account key', () => {
  const storage = new Map()
  const first = setup(storage)
  const second = setup(storage)
  const student = first.login('2024001')
  const admin = second.login('admin')
  first.call('GET', '/api/search', student, {}, { keyword: '第一账号' })
  second.call('GET', '/api/search', admin, {}, { keyword: '第二账号' })
  assert.equal(first.call('GET', '/api/search/history', student)[0].keyword, '第一账号')
  assert.equal(second.call('GET', '/api/search/history', admin)[0].keyword, '第二账号')
  const sameStudent = second.login('2024001')
  second.call('GET', '/api/search', sameStudent, {}, { keyword: '同一账号的新搜索' })
  assert.equal(first.call('GET', '/api/search/history', student)[0].keyword, '同一账号的新搜索')
  first.call('DELETE', '/api/search/history', student)
  assert.equal(second.call('GET', '/api/search/history', sameStudent).length, 0)
  assert.equal(second.call('GET', '/api/search/history', admin)[0].keyword, '第二账号')
})

test('admin-only account APIs reject empty tokens and protect administrator accounts', () => {
  const { call, login, mockDb } = setup()
  assert.throws(() => call('GET', '/api/admin/users'), /请先登录/)
  const student = login('2024001')
  assert.throws(() => call('GET', '/api/admin/users', student), /无权限/)
  const admin = login('admin')
  const result = call('GET', '/api/admin/users', admin)
  assert.equal(result.total, 2)
  assert.equal(result.pageSize, 10)
  assert.ok(result.list.every((item) => !('password' in item) && !('token' in item)))
  assert.throws(
    () => call('PUT', '/api/admin/users/u-admin/status', admin, { isActive: false }),
    /管理员账号/
  )
  assert.throws(
    () => call('PUT', '/api/admin/users/u-student', admin, { email: 'admin@campus.edu.cn' }),
    /已被/
  )
  mockDb.users[0].token = ''
  assert.equal(call('GET', '/api/clubs/c-1').myStatus, null)
  assert.throws(() => call('GET', '/api/user/profile'), /请先登录/)
})

test('disable and enable do not revive old tokens, and a president must hand over first', () => {
  const { call, login } = setup()
  const admin = login('admin'),
    old = login('2024001')
  assert.throws(
    () => call('PUT', '/api/admin/users/u-club/status', admin, { isActive: false }),
    /先更换/
  )
  call('PUT', '/api/admin/users/u-student/status', admin, { isActive: false })
  assert.throws(() => call('GET', '/api/user/profile', old), /失效/)
  assert.throws(() => login('2024001'), /停用/)
  call('PUT', '/api/admin/users/u-student/status', admin, { isActive: true })
  assert.throws(() => call('GET', '/api/user/profile', old), /失效/)
  assert.notEqual(login('2024001'), old)
})

test('handover uses account IDs, preserves former membership and processes pending applications', () => {
  const { call, login, mockDb } = setup()
  const admin = login('admin'),
    oldOwner = login('2021002'),
    student = login('2024001')
  const application = call('POST', '/api/clubs/c-1/applications', student, { message: '测试' })
  call('PUT', '/api/admin/users/u-student', admin, { name: '改名学生' })
  call('PUT', '/api/admin/clubs/c-1/president', admin, {
    userId: 'u-student',
    expectedPresidentId: 'u-club'
  })
  assert.equal(application.status, 'approved')
  assert.equal(mockDb.users.find((u) => u.id === 'u-club').role, 'student')
  assert.equal(mockDb.members.find((m) => m.userId === 'u-club').role, 'member')
  assert.equal(mockDb.members.find((m) => m.userId === 'u-student').role, 'owner')
  assert.throws(() => call('GET', '/api/user/profile', oldOwner), /失效/)
  const fresh = login('2024001')
  const memberCount = mockDb.members.length
  call('PUT', '/api/admin/clubs/c-1/president', admin, {
    userId: 'u-student',
    expectedPresidentId: 'u-club'
  })
  assert.equal(mockDb.members.length, memberCount)
  assert.equal(call('GET', '/api/user/profile', fresh).role, 'clubAdmin')
  assert.throws(
    () =>
      call('PUT', '/api/admin/clubs/c-2/president', admin, {
        userId: 'u-student',
        expectedPresidentId: null
      }),
    /其他社团/
  )
  const newOwnerMember = mockDb.members.find((m) => m.userId === 'u-student')
  assert.throws(
    () => call('PUT', `/api/clubs/c-1/members/${newOwnerMember.id}`, admin, { action: 'remove' }),
    /所有者/
  )
  assert.equal(call('GET', '/api/notifications', fresh).total, 3)
})

test('first appointment promotes existing members, detects stale owners and self password changes revoke sessions', () => {
  const { call, login, mockDb } = setup()
  const admin = login('admin'),
    student = login('2024001')
  mockDb.members.push({
    id: 'existing',
    clubId: 'c-2',
    userId: 'u-student',
    name: '林晓',
    role: 'officer',
    joinedAt: new Date().toISOString()
  })
  assert.throws(
    () =>
      call('PUT', '/api/admin/clubs/c-2/president', admin, {
        userId: 'u-student',
        expectedPresidentId: 'stale'
      }),
    /刷新/
  )
  call('PUT', '/api/admin/clubs/c-2/president', admin, {
    userId: 'u-student',
    expectedPresidentId: null
  })
  assert.equal(
    mockDb.members.filter((m) => m.clubId === 'c-2' && m.userId === 'u-student').length,
    1
  )
  const fresh = login('2024001')
  assert.notEqual(fresh, student)
  call('PUT', '/api/user/password', fresh, { oldPassword: '123456', newPassword: 'self-password' })
  assert.throws(() => call('GET', '/api/user/profile', fresh), /失效/)
  assert.throws(() => login('2024001'), /账号或密码/)
  assert.ok(
    call('POST', '/api/auth/login', '', { account: '2024001', password: 'self-password' }).token
  )
})

test('activity AI preserves refinement filters and manual paging costs no additional model call', () => {
  const { call, login, mockDb } = setup()
  const token = login('2024001')
  const path = '/api/ai/activity-search/'
  assert.throws(() => call('POST', path + 'interpret', '', { question: '周末' }), { code: 401 })
  const first = call('POST', path + 'interpret', token, { question: '这周末有什么体育活动' })
  const next = call('POST', path + 'interpret', token, {
    question: '只看比赛',
    filters: first.filters
  })
  assert.equal(next.filters.category, '体育竞技')
  assert.equal(next.filters.start, first.filters.start)
  assert.equal(next.filters.activityType, '比赛')
  const results = call('POST', path + 'results', token, { filters: {} })
  assert.equal(results.pageSize, 10)
  assert.ok(results.list.every((row) => ['published', 'finished'].includes(row.status)))
  assert.equal([...mockDb.aiDailyModelUsage.values()][0].count, 2)
})

test('club finder shows evidence for real clubs and uses the same account quota', () => {
  const { call, login, mockDb } = setup()
  const token = login('2024001')
  const answer = call('POST', '/api/ai/club-recommendations', token, { question: '摄影，零基础' })
  assert.ok(answer.clubs.length > 0 && answer.clubs.length <= 3)
  for (const club of answer.clubs) {
    assert.ok(mockDb.clubs.some((c) => c.id === club.id))
    assert.ok(club.reasons.some((r) => r.quote.includes('摄影')))
  }
  assert.ok(answer.preferences.questions.includes('是否适合零基础'))
  call('POST', '/api/ai/activity-search/interpret', token, { question: '本周末' })
  assert.equal([...mockDb.aiDailyModelUsage.values()][0].count, 2)
})

test('comparison restricts evidence to selected clubs and shares the daily balance', () => {
  const { call, login, mockDb } = setup()
  const token = login('2024001'),
    ids = mockDb.clubs.slice(0, 2).map((c) => c.id)
  const quota = () => call('GET', '/api/ai/quota', token)
  const day = quota()
  const compared = call('POST', '/api/ai/club-comparison', token, {
    question: '未来两周的活动',
    clubIds: ids
  })
  assert.equal(compared.criteria.days, 14)
  assert.deepEqual(
    Array.from(compared.clubs, (c) => c.id),
    Array.from(ids)
  )
  for (const c of compared.clubs) for (const a of c.activities) assert.equal(a.clubId, c.id)
  assert.equal(quota().remaining, day.remaining - 1)
  assert.equal(call('GET', '/api/ai/quota', login('admin')).remaining, day.limit)
})
