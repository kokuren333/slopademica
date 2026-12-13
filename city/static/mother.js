function motherBadge(){
 const h=v.mother
 if(!h)return ''
 return btn('mother',`<img alt="" src="/static/135himiko.png"><span class="space"><b>135himiko</b><br><small>${h.ticket?'実行中':h.managed?h.managed+'人稼働中':h.force?'待機中':h.enabled?h.minutes+'分ごと':'停止中'} · ${h.used}/${h.cap<0?'無制限':h.cap} 回</small></span><i class="${h.enabled||h.force||h.ticket||h.managed?'live':''}"></i>`,'','motherBadge')
}
function motherPanel(){
 const h=v.mother
 if(!h)return
 const running=!!h.ticket
 const active=h.assistants?.length||running||h.enabled||h.force||h.managed
 const number=(key,label,min,max)=>`<label>${label}<input required name="${key}" type="number" value="${h[key]}" min="${min}" max="${max}"></label>`
 modal('統括コンピュータ',`<section class="sun">
 <img src="/static/135himiko.png" alt="アマテラス型ロボット">
 <div class="space"><small>ASTRA　/　HIGH</small><h3>${esc(h.name)}</h3><small>${esc(project.name)}　·　${esc(h.status)}</small></div>
 ${active?btn('motherStop','■ 停止','','sunStop'):btn('motherOn','▶ ON','','sunOn')}</section>
 <div class="teamRoles"><div><b>研究統括</b><small>${esc(h.status)}</small></div><div><b>指示実行</b><small>${h.assistants?.some(x=>!x.pr)?'対応中':'@アマテラス で呼出'}</small></div><div><b>統合・催促</b><small>${h.assistants?.some(x=>x.pr)?'PR 審査中':h.reminders?'提出依頼中':'待機中'}</small></div></div>
 <div class="sunUsage"><div class="bar"><b>直近24時間　${h.used} / ${h.cap<0?'無制限':h.cap} 回</b><small>次回 ${active?dt(h.due):'—'}</small></div>
 <progress ${h.cap<0?'hidden':''} max="${Math.max(1,h.cap)}" value="${h.used}"></progress><small>統括・実装・指名した研究員の呼び出し合計。新着のない巡回は消費しません。</small></div>
 <div class="card"><b>Codex 研究環境</b>　${v.research_access.web?'公開Web調査 ON':'外部調査 OFF'} · ${v.research_access.workspace?'一時フォルダで実験可':'読み取り専用'} ${btn('researchSettings','権限を設定')}</div>
 <form class="fields" id="motherSettings"><fieldset ${running?'disabled':''}>
 <label>研究・開発の目標<textarea name="goal" maxlength="4000" rows="3" placeholder="例　未解決の不具合を洗い出し、最小人数で再現と反証を進める">${esc(h.goal)}</textarea></label>
 <div class="sunGrid">${number('minutes','巡回間隔（分）',1,1440)}${number('fanout','一度に呼ぶ人数',0,12)}<label>24時間の上限<input type="number" min="1" max="500" name="cap" required value="${h.cap<0?12:h.cap}" ${h.cap<0?'disabled':''}></label></div><div><label class="flex"><input type="checkbox" id="uncapped" ${h.cap<0?'checked':''}>この案件は24時間の上限なし</label></div>
 <label class="flex"><input type="checkbox" id="followResearch" ${h.follow?'checked':''}>研究員の完了報告から次の依頼を自動で出す（継続的に消費）</label>
 <label>報告先<select name="c">${v.channel.map(t=>`<option value="${esc(t.id)}" ${t.id===(h.c||c)?'selected':''}># ${esc(t.name)}</option>`).join('')}</select></label>
 <div class="flex wrap"><button class="primary" type="submit">設定を保存</button>${btn('motherOnce','今すぐ1回巡回')}<small>${h.enabled?'自動巡回 ON':'自動巡回 OFF'}</small></div>
 </fieldset></form>
 <details class="card"><summary><b>実装とテスト → ドラフトPR</b></summary>
 ${h.repo?`<p>${esc(h.repo)} に対する単発の開発指示です。公開可能な内容だけを入力してください。指定ファイルだけを変更し、隔離環境で pytest が通ると専用ブランチに push します。マージは行いません。</p>
 <form id="devOrder" class="fields"><label>実装内容<textarea required name="task" maxlength="3000"></textarea></label>
 <label>対象パス（1行に1つ、12件まで）<textarea required name="paths" placeholder="src/example.py"></textarea></label><button class="primary" ${running||h.force?'disabled':''}>実装・テスト・PR作成を1回許可</button></form>`:'GitHub からリポジトリを接続してください。'}</details>
 <div class="bar"><h3>最近の巡回</h3>${btn('motherRefresh','更新','','link')}</div>
 ${h.history.map(t=>`<details class="card"><summary>${dt(t.created)}　${esc(t.status)} ${t.pr?' · PR #'+Number(t.pr):''}</summary>${md(t.body||'処理中')}</details>`).join('')||'<small>まだ巡回していません。</small>'}`)
 const send=async data=>{
  if($('motherSettings').dataset.busy)return
  $('motherSettings').dataset.busy='1'
  try{await act('mother',data);await load();motherPanel()}catch(e){toast(e.message);if($('motherSettings'))delete $('motherSettings').dataset.busy}
 }
 $('uncapped').onchange=()=>{$('motherSettings').elements.cap.disabled=$('uncapped').checked}
 const values=()=>({...Object.fromEntries(new FormData($('motherSettings'))),follow:$('followResearch').checked,...($('uncapped').checked?{cap:-1}:{})})
 $('motherSettings').onsubmit=e=>{e.preventDefault();send(values())}
 const hook=(name,fn)=>{const b=$('modal').querySelector(`[data-a="${name}"]`);if(b)b.onclick=e=>{e.stopPropagation();fn()}}
 hook('researchSettings',()=>{
  const a=v.research_access
  form('研究環境 · '+project.name,'research_access',[
   ['web','公開Web・論文・GitHubを調査（検索語とURLを外部へ送信）',!!a.web,'check'],
   ['workspace','研究員の一時フォルダへの書き込み・実験を許可（終了時に破棄）',!!a.workspace,'check'],
   ['public_repo','実験用の公開リポジトリ（任意、owner/repo、両方ONで一時取得）',a.public_repo]
  ],{},motherPanel)
 })
 hook('motherOn',()=>{if($('motherSettings').reportValidity())send({...values(),enabled:true})})
 hook('motherOnce',()=>{if($('motherSettings').reportValidity())send({...values(),run:true})})
 hook('motherStop',()=>send({stop:true}))
 hook('motherRefresh',async()=>{await load();motherPanel()})
 if($('devOrder'))$('devOrder').onsubmit=e=>{
  e.preventDefault()
  const d=Object.fromEntries(new FormData(e.target))
  send({development:{repo:h.repo,task:d.task,paths:d.paths.split('\n').map(x=>x.trim()).filter(Boolean)}})
 }
}
