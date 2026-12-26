export function formatYuan(cents) {
  if (cents === null || cents === undefined) return '—'
  const n = Number(cents)
  const sign = n < 0 ? '-' : ''
  const abs = Math.abs(n) / 100
  return `${sign}¥${abs.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

export function toCents(input) {
  const s = String(input ?? '').trim().replace(/[¥￥,，\s]/g, '')
  if (!/^\d+(\.\d{1,2})?$/.test(s)) {
    throw new Error('金额请输入非负数字，最多两位小数')
  }
  const [i, f = ''] = s.split('.')
  const frac = (f + '00').slice(0, 2)
  return parseInt(i, 10) * 100 + parseInt(frac, 10)
}

export function centsToInput(cents) {
  if (cents === null || cents === undefined) return ''
  return (Number(cents) / 100).toFixed(2)
}

export function pad2(n) {
  return String(n).padStart(2, '0')
}

export function dateTimeLocalValue(d = new Date()) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`
}

export function bizDateFromLocal(localStr) {
  if (!localStr) return '—'
  const d = new Date(localStr)
  if (Number.isNaN(d.getTime())) return '—'
  const shifted = new Date(d.getTime() - 4 * 3600 * 1000)
  return `${shifted.getFullYear()}-${pad2(shifted.getMonth() + 1)}-${pad2(shifted.getDate())}`
}

export function isoFromLocal(localStr) {
  if (!localStr) return null
  return `${localStr.length === 16 ? localStr + ':00' : localStr}+08:00`
}

export function fmtTime(iso) {
  if (!iso) return '—'
  return String(iso).replace('T', ' ').replace(/\+\d\d:\d\d$/, '').slice(5, 16)
}

export function fmtDateTime(iso) {
  if (!iso) return '—'
  return String(iso).replace('T', ' ').replace(/\+\d\d:\d\d$/, '').slice(0, 16)
}

export const TX_TYPE_LABELS = {
  expense: '支出',
  split_in: 'AA/代收回款',
  refund: '退款',
  transfer: '转账/占位（不计收支）',
  lend: '借出（不计收支）',
  repay: '还款收回（不计收支）',
  income: '收入（单列）'
}

export const DIRECTION_LABELS = { out: '支出方向 out', in: '收入方向 in' }
export const COST_TYPE_LABELS = { rigid: '刚性', elastic: '弹性', invest: '投资/技术' }
export const SUB_TAG_LABELS = { '': '无', breakfast: '早餐', lunch: '午餐', dinner: '晚餐' }
export const CHANNEL_LABELS = {
  wechat: '微信',
  alipay: '支付宝',
  bank_sms: '银行短信',
  manual: '手工',
  recurring: '周期',
  csv: 'CSV',
  other: '其他'
}
