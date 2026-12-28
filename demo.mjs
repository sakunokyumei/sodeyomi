// A minimal host. Only pass moderated chat and trusted event metadata.
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import assert from 'node:assert/strict'

const worker = spawn(process.env.PYTHON || 'python', ['-m', 'sodeyomi'], {
  stdio: ['pipe', 'pipe', 'inherit']
})
const lines = createInterface({ input: worker.stdout })[Symbol.asyncIterator]()
async function tick(packet, expected) {
  worker.stdin.write(JSON.stringify(packet) + '\n')
  const line = await lines.next()
  assert(!line.done, 'SodeYomi exited unexpectedly')
  const result = JSON.parse(line.value)
  assert.equal(result.action, expected)
  console.log(result.action, result.reason, result.index ?? '')
  return result
}
try {
  const state = { topic: '星の工房', related_terms: ['魔法石', '錬金術'], fill: true }
  const comments = [{text:'今日はいい天気'}, {text:'魔法石どうやって手に入れた？'}]
  await tick({state, comments, timing:{mic:true}}, 'wait')
  await tick({state, comments, timing:{urgent:true}}, 'producer_cue')
  const reply = await tick({state, comments}, 'reply')
  assert.equal(reply.index, 1)
  // The host commits a reply only after rechecking session and permissions.
  await tick({state, timing:{since_reply:1}}, 'wait')
  await tick({state, timing:{silence:24}}, 'topic_talk')
  const moves = [{value:0.95,risk:1,spectacle:1}, {value:0.74,risk:0,spectacle:0}]
  assert.equal((await tick({moves,danger:true}, 'play')).index, 1)
} finally {
  worker.stdin.end()
}
