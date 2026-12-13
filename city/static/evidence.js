const sources=new Map()
function experiences(id){
 const items=v.experience.filter(x=>x.who===id)
 return `<h3>この案件での経験　${items.length} / 12</h3><small>同じ依頼は最新に更新。分身の経験は含めません。削除しても原文と直近の会話は残ります。</small>`+
 items.map(t=>`<div class="card"><small>${dt(t.created)}</small> ${state(find('job',t.job))}<p>${esc(t.body)}</p>${btn('job','根拠',t.job,'link')}${v.me.owner?btn('forget','経験から外す',t.job,'link'):''}</div>`).join('')
}
function evidenceButton(t){
 return btn('evidence',esc(t.project+' · '+(t.title||t.ref.split('/')[1]))+`<p>${esc(t.snippet)}</p>`,t.ref,'card')
}
async function openEvidence(ref){
 try{
 const {item:t,sources:refs,backlinks,report_job}=await api('search',{p,ref})
 const note=t.kind==='note',local=p===t.p
 const link=(a,label)=>btn(a,label,t.id,'link')
 modal(t.title||t.kind,`<small>${esc(t.project)} · ${esc(t.author)} · ${dt(t.created)} ${note?'v'+t.version:''}</small>
 <div class="copy">${md(t.body)}</div>`+
 (note&&local?link('note','全ての版'):'')+
 (local&&t.kind==='message'?link('goto','投稿へ'):'')+
 (local&&t.kind==='job'?link('job','タスクへ'):'')+
 (local&&report_job?btn('job','元タスク',report_job):'')+
 (t.archived?btn('unarchive','原文を復元',ref):'')+
 btn('cite',sources.has(ref)?'根拠から外す':'根拠に追加',ref)+btn('write','ノート作成')+btn('search','全体検索')+
 `<h3>根拠 ${refs.length}</h3>${refs.map(evidenceButton).join('')}<h3>この版を引用したノート ${backlinks.length}</h3>${backlinks.map(evidenceButton).join('')}`)
 }catch(e){toast(e.message)}
}
async function writeNote(t,n,fromMessage){
 const refs=new Map(sources)
 if(n){
 const data=await api('search',{p,ref:[p,'note',n.id,n.version].join('/')})
 for(const r of data.sources)refs.set(r.ref,r.title)
 }
 if(fromMessage)refs.set([p,'message',t.id,0].join('/'),t.author)
 const data={id:n?.id||'',version:n?.version,refs:[...refs.keys()]}
 form('知見ノート','note',[['title','タイトル',t?.title||t?.body.slice(0,40)],['body','本文',t?.body,'area'],['source','出典の補足',t?.source||'']],data,()=>sources.clear())
 const box=document.createElement('div')
 $('fields').prepend(box)
 function draw(){
  box.replaceChildren()
  for(const ref of data.refs){
   const button=document.createElement('button')
   button.type='button'
   button.textContent='根拠 · '+(refs.get(ref)||ref)+' ×'
   button.onclick=()=>{data.refs=data.refs.filter(x=>x!==ref);draw()}
   box.append(button)
  }
 }
 draw()
}
async function discovery(a,id){
 if(a==='evidence')return openEvidence(id)
 if(a==='unarchive'){
  const [project]=id.split('/')
  const {item}=await api('search',{p,ref:id})
  await api('restore-thread',{p:project,root:item.root});await load();return openEvidence(id)
 }
 if(a==='cite'){
  if(sources.has(id))sources.delete(id)
  else sources.set(id,(await api('search',{p,ref:id})).item.title||id)
  return openEvidence(id)
 }
 if(a==='forget'){
  const who=find('job',id).who
  await refresh('forget',{id,who});return click('person',who)
 }
 if(a==='sync'){
  await gh('sync');await load();return discovery('commits')
 }
 if(a==='commits')return modal('共有コミット',`<p>共有した時点の既定ブランチの履歴です。リポジトリへのアクセス権は付与されません。</p>`+
 (v.me.owner?btn('sync','最新50件の件名とSHAを案件内に共有'):'')+
 join(v.commits.map(t=>btn('evidence',`<code>${esc(t.sha.slice(0,10))}</code> ${esc(t.subject)}<br><small>${esc(t.repo)} · ${dt(t.created)}</small>`,[p,'commit',t.sha,0].join('/'),'row'))))
 if(a==='briefing')return v.me.owner?form('全研究員への方針','briefing',[['body','今後の依頼に自動で添付',v.briefing,'area']]):modal('プロジェクト方針',md(v.briefing))
}
