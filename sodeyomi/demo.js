const el = id => document.getElementById(id)
let request = 0
const chat = "やっほー\n目玉焼きに何かける？\n次はどんなゲームする？"
const labels = {wait:"待つ",reply:"選んで返す",review:"判断を保留",crowd_question:"みんなに問いかける",topic_talk:"話題をつなぐ",vibe_react:"一緒に盛り上がる"}
async function update(){
  const id = ++request
  const playing = el("playing").checked, silence = playing ? 0 : +el("time").value
  el("time").disabled = playing
  el("elapsed").value = silence+" 秒"
  const topic = el("topic").value.trim()
  const comments = el("chat").value.split("\n").filter(t=>t.trim()).map(text=>({text}))
  const packet = {comments,state:{topic,continuing:!!topic,fill:true,active:3,segment:el("scene").value},timing:{playing,silence}}
  try {
    const response = await fetch("/v1/describe",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(packet)})
    if (!response.ok) throw Error()
    const p = await response.json()
    if (request!==id) return
    const d = p.decision
    el("action").textContent = d.action
    el("why").textContent = (labels[d.action]||d.action)+"　/　"+d.reason
    el("detail").textContent = playing ? "音声の終了を待機中" : "無音進行の目安は "+p.threshold+" 秒"
    el("rank").replaceChildren(...p.candidates.map(r=>{
      const li = document.createElement("li")
      if (r.index===d.index) li.className="picked"
      li.textContent = (r.index===p.preview?"次候補　":"")+comments[r.index].text+"　"+r.score.toFixed(2)+"　"+r.reason
      return li
    }))
  } catch {
    if (id===request) {el("action").textContent="入力を確認";el("why").textContent="最大512件。接続も確認してください。";el("rank").replaceChildren();el("detail").textContent=""}
  }
}
const buttons = document.querySelectorAll("nav button")
for (const button of buttons) button.onclick = ()=>{
  buttons.forEach(b=>b.setAttribute("aria-pressed",String(button===b)))
  const mode = button.dataset.mode
  el("chat").value = mode==="fill" ? "" : chat
  el("topic").value="目玉焼き"
  el("scene").value="just_chatting"
  el("playing").checked = mode==="hold"
  el("time").value = mode==="fill"?4:0
  update()
}
document.querySelector("form").oninput = update
document.querySelector("form").onsubmit = e=>e.preventDefault()
buttons[0].click()
