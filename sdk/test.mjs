import { spawn } from "node:child_process"
import { createInterface } from "node:readline"
import assert from "node:assert/strict"
import { decide } from "./index.ts"
const p = spawn(process.env.PYTHON || "python", ["-m","sodeyomi.server","--port","0"],{stdio:["ignore","pipe","inherit"]})
try {
  const line = await createInterface({input:p.stdout})[Symbol.asyncIterator]().next()
  const port = Number(new URL(line.value).port)
  assert.equal((await decide({timing:{mic:true, urgent:true}},port)).action,"wait")
  assert.equal((await decide({comments:[{text:"初見です",paid:true}]},port)).index,0)
  assert.equal((await decide({moves:[{value:1,risk:0,spectacle:0}]},port)).action,"play")
  await assert.rejects(decide({timing:{mic:"false"}},port), /400/)
  console.log("SDK integration passed")
} finally { p.kill() }
