export type Profile = {aliases?: string[], related_terms?: string[], playful?: boolean, prefer_questions?: boolean}
export type State = Profile & {
  topic?: string, segment?: string, continuing?: boolean, busy?: boolean, overloaded?: boolean,
  fill?: boolean, planned?: boolean, active?: number, spike?: boolean, memory?: boolean,
  previous?: string[], max_age?: number
}
export type Timing = {
  mic?: boolean, since_owner?: number, owner_gap?: number, since_reply?: number, reply_gap?: number,
  silence?: number, dead_air?: number, poll_result?: boolean, urgent?: boolean, event?: boolean, polling?: boolean
}
export type Comment = {
  text: string, age?: number, paid?: boolean, choice?: boolean, addressed?: boolean,
  recent?: boolean, member?: boolean, similarity?: number | null
}
export type Move = {value: number, risk: number, spectacle: number, repeated?: boolean}
export type Packet = {
  profile?: Profile, state?: State, timing?: Timing, comments?: Comment[],
  screen?: {kind: string, age?: number, danger?: boolean}[], moves?: never
} | {moves: Move[], danger?: boolean, flair?: number}
export type Decision = {
  action: string, reason: string, index: number | null, margin: number | null, emotion: string, motion: string
}

export async function decide(packet: Packet, port = 8766, timeoutMs = 1500): Promise<Decision> {
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("invalid port")
  const response = await fetch("http://127.0.0.1:" + port + "/v1/decide", {
    method: "POST", headers: {"Content-Type":"application/json"}, redirect: "error",
    body: JSON.stringify(packet), signal: AbortSignal.timeout(timeoutMs)
  })
  if (!response.ok) throw Error("SodeYomi HTTP " + response.status)
  const d: Decision = await response.json()
  const n = packet.moves ? packet.moves.length : (d.action === "react" ? packet.screen?.length : packet.comments?.length)
  if (typeof d.action !== "string" || typeof d.reason !== "string" ||
      (d.index !== null && (!Number.isInteger(d.index) || d.index < 0 || d.index >= (n ?? 0)))) {
    throw Error("invalid decision")
  }
  return d
}
