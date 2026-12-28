const el = id => document.getElementById(id)
let request = 0, timer, controller
const reasons = {technical:"音声や映像の障害報告を優先",interval:"返信間隔を待機",topic:"話題に関連",
  playing:"再生中",silence:"無音の目安に到達",empty:"返信候補なし",uncertain:"候補が拮抗",
  weak:"候補の評価が低い",crowd:"反応が集中",question:"質問",welcome:"初見の挨拶",conversation:"通常の投稿"}
const exclusions = {expired:"期限切れ",filtered:"宛先など",ignore:"回答済み・対象外",reaction:"相づち"}
function cancel(){
  ++request
  clearTimeout(timer)
  controller?.abort()
}
const chat = "やっほー\n目玉焼きに何かける？\n次はどんなゲームする？"
const labels = {wait:"待つ",reply:"選んで返す",review:"判断を保留",crowd_question:"みんなに問いかける",topic_talk:"話題をつなぐ",vibe_react:"一緒に盛り上がる"}
async function update(){
  cancel()
  controller = new AbortController()
  const id = request
  const playing = el("playing").checked, silence = playing ? 0 : +el("time").value
  el("time").disabled = playing
  el("elapsed").value = silence+" 秒"
  const topic = el("topic").value.trim()
  const comments = el("chat").value.split("\n").filter(t=>t.trim()).map(text=>({text}))
  const packet = {comments,state:{topic,continuing:!!topic,fill:true,active:3,segment:el("scene").value},timing:{playing,silence}}
  try {
    if (comments.length>512) throw Error("投稿は512件以内にしてください")
    const response = await fetch("/v1/describe",{signal:controller.signal,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(packet)})
    if (!response.ok) throw Error(({413:"入力は512 KiB以内です",400:"話題や投稿の長さを確認してください",503:"混雑中です。少し待ってください"})[response.status] || "サーバーの状態を確認してください")
    const p = await response.json()
    if (request!==id) return
    const d = p.decision
    el("action").textContent = d.action
    el("why").textContent = (labels[d.action]||d.action)+"　/　"+(reasons[d.reason]||"判断理由")+" ("+d.reason+")"
    el("detail").textContent = playing ? "音声の終了を待機中" : "無音進行の目安は "+p.threshold+" 秒、あと "+p.remaining+" 秒"
    const excluded = Object.values(p.excluded)
    if (excluded.length) el("detail").textContent += "　個別返信から除外 "+excluded.length+"件（"+[...new Set(excluded.map(x=>exclusions[x]))].join("・")+"）"
    el("rank").replaceChildren(...p.candidates.map(r=>{
      const li = document.createElement("li")
      if (r.index===d.index) li.className="picked"
      li.textContent = (r.index===p.preview?"次候補　":"")+comments[r.index].text+"　"+r.score.toFixed(2)+"　"+r.reason
      return li
    }))
  } catch (error) {
    if (id===request) {el("action").textContent="入力を確認";el("why").textContent=error instanceof TypeError ? "ローカルサーバーへの接続を確認してください" : error.message;el("rank").replaceChildren();el("detail").textContent=""}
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
const form = document.querySelector("form")
form.oninput = e=>{
  cancel()
  if (!e.isComposing) timer=setTimeout(update,140)
}
form.oncompositionstart = cancel
form.oncompositionend = ()=>{ cancel(); timer=setTimeout(update,140) }
document.querySelector("form").onsubmit = e=>e.preventDefault()
buttons[0].click()
