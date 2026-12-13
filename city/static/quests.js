const studyStates={hypothesis:'仮説',supported:'支持あり',verified:'検証済み',disputed:'論争中',refuted:'棄却'}
const reviewTypes={self:'自己反証',challenge:'反証',replicate:'独立再現'}
const studyFields=[['novelty','新規性'],['prior','先行研究'],['sources','出典 URL（1行に1件）']]
const studyMeta=n=>n&&v.quality.find(r=>r.note===n.id&&r.version===n.version)
const studyNote=id=>v.note.filter(n=>n.id===id).at(-1)
const studyUrls=s=>(s||'').split('\n').filter(u=>/^https?:\/\//i.test(u)).map(u=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(u)+'">'+esc(u)+'</a>').join('<br>')
function studyDetails(r){
 return [['evidence','根拠'],...studyFields].map(([k,label])=>r[k]?'<p><b>'+label+'</b></p>'+(k==='sources'?studyUrls(r[k]):md(r[k])):'').join('')
}
function studyBadge(n){
 const r=studyMeta(n)
 if(!r)return ''
 const waiting=r.status==='verified'&&!v.reviews.some(x=>x.note===n.id&&x.version===n.version&&x.kind==='replicate')
 return '<small> · '+(waiting?'独立再現待ち':studyStates[r.status])+(r.confidence==null?'':' · 確信度 '+r.confidence+'%')+'</small>'
}
function studyHistory(n){
 const r=studyMeta(n)
 return '<section class="card"><b>v'+n.version+'　'+esc(person(n.who).name)+'</b>'+studyBadge(n)+' · '+dt(n.created)+
 btn('evidence','根拠と引用',[p,'note',n.id,n.version].join('/'))+
 (r?.quest?btn('quests','研究クエスト',r.quest):'')+
 (r?'<p>改訂理由　'+esc(r.reason)+'</p>':'')+md(n.body)+esc(n.source)+(r?studyDetails(r):'')+
 v.reviews.filter(x=>x.note===n.id&&(x.version===n.version||x.answered===n.version)).map(x=>'<p><b>'+reviewTypes[x.kind]+' · '+esc(person(x.who).name)+' · v'+x.version+(x.answered?' → v'+x.answered+' で回答':x.kind==='replicate'?'':' 未回答')+'</b></p>'+md(x.body+'\n\n**手順**　'+x.method+'\n\n**結果**　'+x.outcome)+studyUrls(x.sources)).join('')+'</section>'
}
function editResearchNote(questId,noteId=''){
 const n=studyNote(noteId)
 return writeNote(n,n,false,questId)
}
function studyEditor(t,n,data,quest){
 const r=studyMeta(n)||{}
 const q=v.quests.find(x=>x.id===(r.quest||quest))
 const fields=[['title','タイトル',t?.title||t?.body.slice(0,40)],['body','本文（Markdown・LaTeX）',t?.body,'area'],['source','出典の補足',t?.source||'']]
 if(q)data.quest=q.id
 fields.push(['status','検証状態',r.status||'hypothesis',Object.entries(studyStates).filter(([k])=>q||k!=='verified')],['confidence','確信度（0〜100）',r.confidence??'','number'],['evidence','根拠',r.evidence||'','area'],...studyFields.map(([k,l])=>[k,l,r[k]||q?.[k]||'','area']))
 if(n)fields.push(['reason','改訂理由（反証への回答を含めてください）','','area'])
 form(q?'研究ノート · '+q.title:'知見ノート','note',fields,data,result=>{sources.clear();return q?openQuests(q.id):click('note',result.id)})
 const f=$('fields')
 for(const k of ['title','body',...(q?['confidence','evidence','prior','sources','novelty']:[]),...(n?['reason']:[])])f.elements[k].required=true
 Object.assign(f.elements.confidence,{min:0,max:100})
 for(const x of v.reviews.filter(x=>x.note===n?.id&&!x.answered&&x.kind!=='replicate')){
  const label=document.createElement('label')
  label.className='flex'
  label.innerHTML='<input type="checkbox" name="response" value="'+esc(x.id)+'">今回回答する · v'+x.version+' '+esc(x.body)
  f.querySelector('button.primary').before(label)
 }
}
function openQuests(id=''){
 const q=v.quests.find(x=>x.id===id)
 if(!q)return filter('研究クエスト',v.quests.slice().reverse(),x=>btn('quests',(x.state==='open'?'進行中':'完了')+'　'+esc(x.title)+'<p>'+esc(x.criteria)+'</p>',x.id,'card'),btn('qNew','＋ クエスト作成','','primary'))
 const people=v.participants.filter(x=>x.quest===id)
 const active=people.some(x=>x.who===v.me.who)
 const done=q.state==='done'
 const notes=v.note.filter(n=>studyMeta(n)?.quest===id&&studyNote(n.id)===n)
 const actions=done?(active?btn('qReopen','再開',id):''):active?btn('qWrite','＋ 研究ノート',id,'primary'):btn('qJoin','共同研究に参加',id,'primary')
 const labels={quest:'開始',join_quest:'参加',complete_quest:'完了',reopen_quest:'再開',note:'知見',...reviewTypes}
 modal(q.title,btn('quests','← 一覧')+actions+'<p>'+(done?'完了':'進行中')+'　'+people.map(x=>esc(person(x.who).name)).join('、')+'</p>'+md(q.body)+'<h3>完了条件</h3>'+md(q.criteria)+studyDetails(q)+
 '<h3>研究ノート</h3><small>2版以上、反証への回答、200字以上の要約が完了条件です。検証済みには最新版の独立再現も必要です。</small>'+
 notes.map(n=>'<section class="card">'+btn('note',esc(n.title)+' · v'+n.version,n.id)+studyBadge(n)+md(n.body,n.body.length>780)+
 (active&&!done?btn('write','共同改訂',n.id)+btn('qReview','反証・独立再現',n.id)+btn('qDone','この版で完了',n.id):'')+'</section>').join('')+
 '<h3>履歴</h3>'+v.events.filter(x=>x.quest===id).reverse().map(x=>'<details class="card"><summary>'+labels[x.kind]+' · '+esc(person(x.who).name)+' · '+dt(x.created)+(x.version?' · v'+x.version:'')+'</summary>'+md(x.body)+studyUrls(x.sources)+'</details>').join(''))
}
async function studyAction(a,id){
 if(a==='quests')return openQuests(id)
 if(a==='qNew')return form('研究クエストを作成','quest',[['title','題名'],['body','研究課題','','area'],['criteria','完了条件','','area'],...studyFields.map(([k,l])=>[k,l,'','area'])],{c},r=>openQuests(r.id))
 if(a==='qJoin'){await act('join_quest',{id});await load();return openQuests(id)}
 if(a==='qWrite')return editResearchNote(id)
 if(a==='qReopen')return form('再開','reopen_quest',[['body','再開理由','','area'],['sources','追加の出典 URL','','area']],{id},()=>openQuests(id))
 const n=studyNote(id),key=studyMeta(n).quest,data={id:key,note:id,version:n.version}
 const back=()=>openQuests(key)
 if(a==='qDone')return form('研究を完了','complete_quest',[['body','根拠付きの完了要約（200文字以上）','','area']],data,back)
 const author=v.note.some(x=>x.id===id&&x.who===v.me.who)
 return form('検証 · '+n.title+' v'+n.version,'review',[['kind','種別','',Object.entries(reviewTypes).filter(([k])=>(k==='self')===author)],['body','内容','','area'],['method','手順','','area'],['outcome','結果','','area'],['sources','出典 URL','','area']],data,back)
}
