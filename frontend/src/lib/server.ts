import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'

/** What this server offers (GET /api/health): the planner, the demo tools, the one-click demo bank, the WeCom bot.
 *  One cached query for every page that asks. */
export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: api.health, staleTime: 60_000 })
}

/** Where a request was made, when not in this app (a conversation's kind, backend Conversation.kind): [zh, en]. */
export const CHANNELS: Record<string, [string, string]> = {
  wechat: ['微信', 'WeChat'],
  wecom: ['企业微信', 'WeCom'],
  miniprogram: ['微信小程序', 'the Mini Program'],
  wechat_ai: ['微信 AI', 'WeChat AI'],
}
