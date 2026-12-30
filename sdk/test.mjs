import { spawn } from "node:child_process"
import { createInterface } from "node:readline"
import assert from "node:assert/strict"
const { decide, describe } = await import(process.env.SODE_SDK || "./index.ts")
const p = spawn(process.env.PYTHON || "python", ["-m","sodeyomi.server","--port","0"],{stdio:["ignore","pipe","inherit"]})
// Allow slower cold starts on hosted Windows runners without changing SDK defaults.
const integrationTimeout = 10000
try {
  const line = await createInterface({input:p.stdout})[Symbol.asyncIterator]().next()
  const port = Number(new URL(line.value).port)
  assert.equal((await decide({timing:{mic:true, urgent:true}},port,integrationTimeout)).action,"wait")
  assert.equal((await decide({comments:[{text:"初見です",paid:true}]},port,integrationTimeout)).index,0)
  assert.equal((await decide({moves:[{value:1,risk:0,spectacle:0}]},port,integrationTimeout)).action,"play")
  await assert.rejects(decide({timing:{mic:"false"}},port,integrationTimeout), /400/)
  const plan = await describe({state:{fill:true, active:3},timing:{silence:4,since_reply:4}},port,integrationTimeout)
  assert.equal(plan.threshold,4)
  assert.equal(plan.decision.action,"crowd_question")
  const contextualPacket = {profile:{contextual:true},
    state:{topic:"留め具", continuing:true, utterances:["いま留め具を取り付けているよ。"]},
    comments:[{text:"留め具はどこで買った？",addressee:"other"},
              {text:"留め具は何で固定するの",addressee:"self",turn_similarity:0.9}],
    screen:[{kind:"flash",age:0.1}]}
  const contextual = await describe(contextualPacket,port,integrationTimeout)
  assert.equal(contextual.decision.index,1)
  assert.deepEqual(contextual.decision,await decide(contextualPacket,port,integrationTimeout))
  assert.deepEqual(contextual.excluded,{0:"other_addressee"})
  assert.equal(contextual.confidence,null)
  assert.equal((await fetch("http://127.0.0.1:"+port+"/")).status,200)
  assert.equal((await fetch("http://127.0.0.1:"+port+"/v1/describe",{
    method:"POST",headers:{Origin:"https://example.org"}})).status,403)
  console.log("SDK integration passed")
} finally { p.kill() }

const original = globalThis.fetch
try {
  const packet = {comments:[{text:"test"}]}
  const base = {reason:"test",index:null,margin:null,emotion:"",motion:"",action:"wait"}
  for (const changes of [{action:"reply"}, {action:"play",index:0}, {action:"unknown"},
                         {action:"react",index:0}, {action:"reply",index:1}, {index:0}]) {
    globalThis.fetch = async()=>Response.json({...base,...changes})
    await assert.rejects(decide(packet), /invalid decision/)
  }
  for (const changes of [{preview:1}, {group:[-1]}, {candidates:[{index:1}]}]) {
    globalThis.fetch = async()=>Response.json({decision:base,preview:null,group:[],candidates:[],
      excluded:{},contributions:{},...changes})
    await assert.rejects(describe(packet), /invalid direction/)
  }
} finally { globalThis.fetch = original }
