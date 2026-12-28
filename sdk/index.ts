export type Profile = {personality?: "balanced"|"comic"|"dry"|"gentle", quality?: "balanced"|"fast"|"careful", aliases?: string[], related_terms?: string[], playful?: boolean, prefer_questions?: boolean}
export type State = Profile & {
  topic?: string, segment?: string, continuing?: boolean, busy?: boolean, overloaded?: boolean,
  fill?: boolean, planned?: boolean, active?: number, spike?: boolean, memory?: boolean,
  previous?: string[], max_age?: number, utterances?: string[], answered?: string[], callbacks?: string[],
  topic_turns?: number, pace?: number, connected?: boolean
}
export type Timing = {
  mic?: boolean, since_owner?: number, owner_gap?: number, since_reply?: number, reply_gap?: number,
  playing?: boolean, generating?: boolean, partner?: boolean, since_partner?: number, partner_gap?: number,
  pause?: "auto"|"thought"|"joke"|"question"|"exhausted"|"awkward", fill_gap?: number,
  silence?: number, dead_air?: number|null, poll_result?: boolean, urgent?: boolean, event?: boolean, polling?: boolean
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

export type Direction = {
  decision: Decision, threshold: number, remaining: number, pause: string,
  preview: number|null, group: number[], confidence: number|null,
  candidates: {index:number, tier:number, score:number, reason:string}[],
  contributions: Record<string, Record<string,number>>, excluded: Record<string,string>,
  stance:string, expression:string, gaze:string, gesture:string, length:string,
  energy:number, humor:number, clip:number, topic_action:string, next_actions:string[]
}

async function post(packet: Packet, port: number, timeoutMs: number, path: string) {
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("invalid port")
  const response = await fetch("http://127.0.0.1:" + port + "/v1/" + path, {
    method: "POST", headers: {"Content-Type":"application/json"}, redirect: "error",
    body: JSON.stringify(packet), signal: AbortSignal.timeout(timeoutMs)
  })
  if (!response.ok) throw Error("SodeYomi HTTP " + response.status)
  return response.json()
}

export async function describe(packet: Extract<Packet, {moves?:never}>, port = 8766, timeoutMs = 1500): Promise<Direction> {
  const result: Direction = await post(packet,port,timeoutMs,"describe")
  validate(packet,result.decision)
  return result
}

export async function decide(packet: Packet, port = 8766, timeoutMs = 1500): Promise<Decision> {
  return validate(packet,await post(packet,port,timeoutMs,"decide"))
}

function validate(packet: Packet, d: Decision) {
  const n = packet.moves ? packet.moves.length : (d.action === "react" ? packet.screen?.length : packet.comments?.length)
  if (typeof d.action !== "string" || typeof d.reason !== "string" ||
      (d.index !== null && (!Number.isInteger(d.index) || d.index < 0 || d.index >= (n ?? 0)))) {
    throw Error("invalid decision")
  }
  return d
}
