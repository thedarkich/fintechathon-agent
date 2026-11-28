// Shared interface copy, Chinese and English. Page-specific copy is written inline with tr(en, zh).
export const zh = {
  brand: '中联银行',
  brand_en: 'Central Union Bank',
  tagline: '你说一句，我来办；动钱之前，先问你。',

  // plan outcomes
  outcome_done: '已办成',
  outcome_awaiting: '待确认',
  outcome_awaiting_guardian: '等家人确认',
  outcome_scheduled: '已安排',
  outcome_failed: '未办成',
  outcome_cancelled: '已取消',
  outcome_rolled_back: '已撤销',
  outcome_clarifying: '待补充',
  outcome_running: '办理中',

  // tables
  col_time: '时间',
  col_event: '结果',
  col_detail: '内容',
  col_hash: '哈希',

  ledger_title: '记录',
  ledger_empty: '还没有记录。',
}

export type Strings = typeof zh

export const en: Strings = {
  brand: '中联银行',
  brand_en: 'Central Union Bank',
  tagline: 'Say it once. We do it. Money only moves when you say yes.',

  outcome_done: 'Done',
  outcome_awaiting: 'Waiting for you',
  outcome_awaiting_guardian: 'Waiting for your family',
  outcome_scheduled: 'Scheduled',
  outcome_failed: 'Not done',
  outcome_cancelled: 'Cancelled',
  outcome_rolled_back: 'Undone',
  outcome_clarifying: 'Needs a detail',
  outcome_running: 'Running',

  col_time: 'Time',
  col_event: 'Result',
  col_detail: 'Detail',
  col_hash: 'Hash',

  ledger_title: 'History',
  ledger_empty: 'Nothing recorded yet.',
}
