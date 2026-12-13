function forkLabel(id){
 let b=v.branch.find(x=>x.job===id)
 if(!b?.parent)return ''
 return ' ↳ 分身 '+(v.branch.filter(t=>t.parent===b.parent).indexOf(b)+1)
}
function commands(){
 modal('スラッシュコマンド',`<div class="copy">/fork @ミオ 条件Aを検証 | 条件Bを検証
独立した分身を呼びます。各分身には区切った依頼文だけを渡します。資料が必要なら依頼に含めてください。

/ask @ミオ 質問
/work @サク 作業内容
本人の文脈を引き継いで依頼します。

/people　研究員名簿
/jobs　タスク一覧
/quests　研究クエスト
/notes　知見ノート
/search　全体検索
/help　この案内</div>`+btn('startSplit','分身の依頼を書く','','primary'))
}

'use strict'
const $=id=>document.getElementById(id)
const esc=x=>String(x??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]))
const btn=(act,txt,id='',cls='')=>`<button type="button" data-a="${act}" data-id="${esc(id)}" class="${cls}">${txt}</button>`
const tag=(txt,cls='')=>`<span class="tag ${cls}">${esc(txt)}</span>`
const dt=t=>t?new Date(t*1000).toLocaleString('ja-JP',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'—'
const match=(str,q)=>str.toLowerCase().includes(kana(q).toLowerCase())
const kana=x=>x.replace(/[ぁ-ゖ]/g,c=>String.fromCharCode(c.charCodeAt(0)+96))
let v,p,c,project,root='',targets=[],asset='',last='',busy=false,expanded=new Set(),picks=[],sendId,quote=[],stamp='',current=0
const find=(t,k)=>v[t].find(a=>a.id===k)
const person=k=>k==='135himiko'?{id:k,name:'アマテラス',kind:'mother',role:'指示実行',color:'#15535a'}:find('person',k)||{name:'退出済み',color:'#556776',id:k}
const mem=k=>v.member.find(m=>m.who===k)
const service=k=>find('service',k)
const role=k=>mem(k)?.role||person(k).role
function ava(k,mini=false){
 if(k==='135himiko')return '<img src="/static/135himiko.png" class="avatar" alt="135himiko">'
 const pic=find('profiles',k)?.portrait
 const style=pic?'background-image:url(/static/avatars/'+pic.sheet+'.webp);'+pic.style:''
 return `<span class="avatar ${mini?'mini':''}" style="background-color:${esc(person(k).color)};${style}" aria-hidden="true">${pic?'':esc(person(k).name.slice(0,2))}</span>`
}
const join=xs=>xs.join('')||'<div class="empty">まだありません</div>'
function toast(msg){
 if($('modal').open){$('feedback').textContent=msg;return}
 $('toast').textContent=msg;$('toast').hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>$('toast').hidden=true,4500)
}
async function api(path,data){
 const opt={headers:{'X-City':'1'}}
 if(data){opt.method='POST';opt.body=data instanceof FormData?data:JSON.stringify(data);if(!(data instanceof FormData))opt.headers['Content-Type']='application/json'}
 const r=await fetch('/api/'+path,opt)
 if(r.status===401){$('modal').close();$('app').hidden=true;$('login').hidden=false;v=null}
 const x=await r.json();if(!r.ok)throw Object.assign(Error(x.error||r.status),{status:r.status});return x
}
async function act(op,d={}){return api('do',{p,op,...d})}
function modal(title,html){
 $('modal').innerHTML=`<div class="bar"><h2>${esc(title)}</h2>${btn('close','✕')}</div><output id="feedback"></output>${html}`
 if(!$('modal').open)$('modal').showModal()
 $('modal').scrollTop=0
}
const rendered=new Map()
function md(input,folded=false){
 const key=(folded?'1':'0')+input
 if(rendered.has(key))return rendered.get(key)
 let s=String(input||'').replace(/\r\n?/g,'\n')
 const fence=s.trim().match(/^(`{3,}|~{3,})[ \t]*(markdown|md|mdown|file:[^\n]+\.md)?[ \t]*\n([\s\S]*?)\n\1$/i)
 if(fence&&(fence[2]||/^#{1,6}\s|^\s*[-*] |\*\*.+\*\*|^\|.+\|/m.test(fence[3])))s=fence[3]
 if(folded)s=s.slice(0,780)+'…'
 const node=document.createElement('div')
 node.className='markdown'
 try{
  const renderer=new marked.Renderer()
  renderer.html=token=>esc(token.text)
  node.append(DOMPurify.sanitize(marked.parse(s,{gfm:true,breaks:true,renderer}),{
   ALLOWED_TAGS:'a p ul li ol pre code em strong br del hr blockquote table thead tbody tr th td h1 h2 h3 h4 h5 h6'.split(' '),
   ALLOWED_ATTR:['href','title','start'],ALLOW_DATA_ATTR:false,ALLOW_ARIA_ATTR:false,RETURN_DOM_FRAGMENT:true
  }))
  for(const a of node.querySelectorAll('a')){
   if(!/^https?:\/\//i.test(a.getAttribute('href')||'')){a.removeAttribute('href');continue}
   a.target='_blank';a.rel='noopener noreferrer'
  }
 }catch{node.textContent=s}
 renderMathSafe(node)
 const html=node.outerHTML
 if(rendered.size>=200)rendered.delete(rendered.keys().next().value)
 rendered.set(key,html)
 return html
}
function media(id){
 let a=find('asset',id)
 if(!a)return ''
 let url='/files/'+a.id,type=a.media.split('/')[0]
 return `<div class="card">${type==='image'?`<img src="${url}" class="media" loading="lazy" alt="${esc(a.name)}">`:['audio','video'].includes(type)?`<${type} class="media" controls preload="metadata" src="${url}"></${type}>${btn('timestamp','時刻を引用',id,'link')}`:''}<a href="${url}" download="${esc(a.name)}">${esc(a.name)}</a> <small>${(a.size/1048576).toFixed(2)} MB · ${a.storage}</small>${btn('hash','SHA-256',id)}</div>`
}
const phases={queued:'配信待ち',running:'実行中',done:'報告済み',failed:'実行エラー',cancelled:'停止',expired:'期限切れ'}
function state(j){
 const verdict=v.judgment.filter(x=>x.job===j.id&&x.artifact===j.artifact).at(-1)
 const exp=j.state==='running'&&j.deadline<=Date.now()/1000
 return tag(exp?'期限切れ':phases[j.state],j.state==='running'?'good':'')+(j.state==='done'?tag(verdict?verdict.verdict==='pass'?(verdict.reason.startsWith('--yolo 自動受理')?'自動受理':'合格'):'不一致':'判定待ち',verdict?.verdict==='pass'?'good':'hot'):'')
}
function msg(m,thread=false){
 const branch=v.branch.find(t=>t.msg===m.id)
 const replies=v.message.filter(r=>r.parent===m.id)
 const cold=v.archives.some(t=>t.root===(m.parent||m.id))
 const folded=m.body.length>780&&!expanded.has(m.id)
 const reacts=v.reactions.filter(r=>r.msg===m.id)
 const work=v.job.filter(j=>j.root===m.id)
 return `<article class="msg ${root===m.id?'replying':''}" id="m${m.id}">${ava(m.who)}<div class="space"><div class="msghead">${btn('person',esc(m.author)+forkLabel(branch?.job),m.who)}${tag(role(m.who)||'記録')}<small>${dt(m.created)} · ${m.session.startsWith('auto:')?(branch?.parent?'独立セッション':'本体'):esc(m.session)}</small>${m.session==='guide'?tag('案内'):''}</div>
 ${m.parent?btn('goto','↳ '+esc(find('message',m.parent)?.author)+' の投稿',m.parent,'link'):''}<div>${JSON.parse(m.targets).map(k=>tag('@'+person(k).name,'good')).join(' ')}</div>${cold?btn('restore','R2 · 原文を復元',m.parent||m.id,'link'):''}<div class="copy">${md(m.body,folded)}</div>${m.body.length>780?btn('expand',folded?'全文を読む ↓':'折りたたむ ↑',m.id,'link'):''}${media(m.blob)}
 ${work.length?`<div class="flex wrap">${work.map(j=>btn('job',esc(person(j.who).name)+forkLabel(j.id)+' '+state(j),j.id)).join('')}</div>`:''}
 <div class="msgfoot">${btn('thread','↳ 返信',m.parent||m.id,'thread')}
 ${replies.length?btn('goto',replies.length+'件 · 最初の返信へ',replies[0].id):''}${btn('evidence','根拠',[p,'message',m.id,0].join('/'))}${['👍','🔍','❤️','✅'].filter((x,i)=>i===0||reacts.some(r=>r.value===x)).map(x=>btn('react',x+' '+(reacts.filter(r=>r.value===x).length||''),m.id+':'+x,reacts.some(r=>r.who===v.me.who&&r.value===x)?'on':'')).join('')}
 ${btn('emoji','＋',m.id)}${btn('quote',quote.includes(m.id)?'引用を解除':'全文を引用',m.id)}${btn('memo','ノートへ',m.id)}</div></div></article>`
}
function row(k,action='person',extra=''){
 const x=person(k),profile=find('profiles',k)
 return btn(action,`${ava(k,true)}<span class="space ellipsis">${esc(x.name)} <small>${esc(role(k))} ${esc(profile?.lab)}</small></span>${extra}`,k,'row')
}
function side(){
 const nav=(a,icon,txt,count='')=>btn(a,`<span class="icon">${icon}</span>${txt}<small class="count">${count}</small>`)
 let run=v.job.filter(j=>j.state==='running').length
 $('side').innerHTML=`<div class="brand"><img src="/static/mark.svg">Slopademica</div>${btn('projects',`<span class="space ellipsis">${esc(project.name)}</span>⌄`,'','project')}
 ${motherBadge()}
 ${nav('people','◎','研究員名簿',v.member.length-1)}${nav('jobs','◫','タスク',run||'')}${nav('approvals','◇','判断待ち',v.approval.filter(t=>t.state==='pending').length||'')}${nav('briefing','◎','プロジェクト方針')}${nav('commits','⑂','共有コミット')}${nav('quests','△','研究クエスト',v.quests.filter(x=>x.state==='open').length||'')}${nav('notes','◇','知見ノート')}${nav('assets','▱','共有ファイル')}${nav('archives','◴','保管したログ',v.archives.length||'')}
 ${v.me.owner?nav('schedules','◷','定期実行',v.schedule.filter(x=>x.enabled).length||'')+nav('services','⚙','サービス・モデル')+nav('github','⑂','GitHub')+nav('tokens','⚿','認証・セッション'):''}
 <div class="bar heading">チャンネル ${v.can_research?btn('newChannel','＋','','count'):''}</div>
 ${v.channel.map(x=>{const unread=v.message.filter(m=>m.c===x.id&&m.seq>(v.seen.find(z=>z.c===x.id)?.last||0)&&m.who!==v.me.who).length;return btn('channel',`<span class="icon">#</span><span class="space ellipsis">${esc(x.name)}</span>${unread&&x.id!==c?`<b class="count">${unread}</b>`:''}`,x.id,x.id===c?'active':'')}).join('')}
 <div class="heading">ワークスペース</div>${v.me.owner?nav('startup','◉',v.yolo?'YOLO 自動承認':'起動・承認モード')+nav('rate','◷','派生レート',v.rate.limit<0?'無制限':v.rate.used+'/'+v.rate.limit)+nav('autonomy','◎',v.autonomy?'研究員の自律権限 ON':'研究員の自律権限 OFF')+nav('settings','◈','プロジェクト設定')+nav('audit','≡','操作履歴'):''}
 <div class="profile">${btn('account',ava(v.me.who,true)+`<span class="space ellipsis">${esc(person(v.me.who).name)}<br><small>${esc(v.me.session)}</small></span>⋯`)}</div>`
}
function right(){
 let highlighted=[...new Set([...v.message.slice().reverse().flatMap(m=>[m.who,...JSON.parse(m.targets)]),...v.member.map(x=>x.who)])].filter(k=>mem(k)&&k!=='owner')
 $('right').innerHTML=`<div class="bar"><h3>ワークスペース</h3>${btn('showright','閉じる','','mobile')}</div><div class="vista"><img src="/static/city.svg" alt=""><div><b>${esc(project.name)}</b> ${project.paused?tag('停止中','hot'):tag('非公開','good')}<br><small>${v.member.length} メンバー · ${v.channel.length} チャンネル</small></div></div>
 <div class="bar"><h3>最近のメンバー</h3>${btn('people','一覧 →','','link')}</div>
 ${highlighted.slice(0,5).map(k=>row(k,'person',btnInline(k))).join('')}
 <div class="bar"><h3>タスク</h3>${btn('jobs','すべて','','link')}</div>
 ${v.job.length?v.job.slice(-4).reverse().map(j=>btn('job',`<div class="ellipsis">${esc(j.request)}</div><small>${esc(person(j.who).name)}${forkLabel(j.id)} · ${esc(j.artifact)}</small> ${state(j)}`,j.id,'card')).join(''):'<small>担当をメンションして「作業依頼」を選ぶと、進捗がここに表示されます。</small>'}
 ${v.me.owner?`<h3>実行枠</h3><small>プロジェクト ${project.slots} 並列まで<br>都市全体 ${v.system.workers} 並列まで<br>モデル呼び出し ${v.budget.used} / ${v.budget.limit<0?'無制限':v.budget.limit} 回（24h）</small>`:''}`
}
function btnInline(k){return v.job.some(j=>j.who===k&&j.state==='running')?tag('実行中','good'):'<small>@</small>'}
function render(jump=false){
 side();right()
 const ch=find('channel',c)
 $('top').innerHTML=btn('menu','☰','','mobile')+`<div class="space ellipsis"><button type="button" class="mobile projectJump ellipsis" data-a="projects">${esc(project.name)} ▾</button><h2 class="ellipsis"># ${esc(ch.name)}</h2><small>${esc(ch.topic)}</small></div>`+(v.yolo?btn('startup','YOLO 自動承認','','yolo'):'')+btn('search','全体検索')+btn('people','◎ '+v.member.length)+btn('showright','⋯','','mobile')
 $('top').firstElementChild.id='menu';$('top').lastElementChild.id='showright'
 $('menu').setAttribute('aria-label','チャンネルを開く')
 $('showright').setAttribute('aria-label','ワークスペースを開く')
 let stream=$('stream'),bottom=stream.scrollHeight-stream.scrollTop-stream.clientHeight<70
 let a=v.message.filter(m=>m.c===c)
 let html=`<div class="intro"><span class="symbol">#</span><h1>${esc(ch.name)}</h1><small>${esc(project.name)}　/　${esc(ch.topic)}</small></div>`
 let day=''
 for(let m of a){
 const d=new Date(m.created*1000).toLocaleDateString('ja-JP',{month:'long',day:'numeric',weekday:'short'})
 if(d!==day){html+=`<div class="date"><span>${d}</span></div>`;day=d}
 html+=msg(m,!!root)
 }
 if(html!==last||jump){
 const times=[...stream.querySelectorAll('video,audio')].map(x=>[x.src,x.currentTime,!x.paused])
 stream.innerHTML=html;last=html
 for(let x of stream.querySelectorAll('video,audio')){let t=times.find(y=>y[0]===x.src);if(t&&t[1]){x.currentTime=t[1];if(t[2])x.play().catch(()=>{})}}
 if(jump||bottom)stream.scrollTop=stream.scrollHeight
 }
 $('attach').hidden=!v.can_research;$('mode').hidden=!v.can_research
 drawTargets()
 let seq=Math.max(0,...a.map(m=>m.seq))
 if(seq>(v.seen.find(z=>z.c===c)?.last||0)&&document.visibilityState==='visible')act('seen',{c,seq}).catch(()=>{})
}
const initial=new URLSearchParams(location.search)
let preferred=initial.get('p'),preferredChannel=initial.get('c'),switching=0
function rememberView(){
 const route=location.pathname+'?'+new URLSearchParams({p,c})
 if(location.pathname+location.search!==route||location.hash)history.replaceState(null,'',route)
}
async function load(next=p||preferred,jump=false){
 let n=++current
 if(next!==p)switching=n
 let data
 try{
  data=await api('view'+(next?'?p='+encodeURIComponent(next):''))
 }catch(e){
  if(n!==current)return
  if(v||!next||![400,403,404].includes(e.status))throw e
  data=await api('view')
 }finally{if(switching===n)switching=0}
 if(n!==current)return
 if(p!==data.p){sources.clear();reset();c=null;root='';jump=true}
 v=data;p=v.p;project=v.projects.find(x=>x.id===p)
 c=find('channel',c||preferredChannel)?.id||v.channel[0].id
 preferred=preferredChannel=null
 rememberView()
 $('app').hidden=false;$('login').hidden=true
 $('app').classList.remove('loading');render(jump)
}

function pool(){return [...v.member,...v.person.filter(t=>!mem(t.id)&&t.kind==='agent').map(t=>({who:t.id}))]}
function reset(){
 targets=[];asset='';quote=[];sendId=null;$('body').value='';$('mode').value='share';$('history').checked=$('fork').checked=false;$('suggest').hidden=true
}
function drawTargets(){
 $('reply').innerHTML=(root?btn('back','↳ 返信を取り消す ×'):'')+quote.map(k=>btn('quote','引用 '+esc(find('message',k)?.author)+' ×',k)).join('')+(asset?btn('remove','添付 ×'):'')
 $('address').innerHTML=targets.map(k=>btn('drop','@'+esc(person(k).name)+' ×',k)).join('')
 $('hint').textContent=$('mode').value==='share'?'共有 · Ctrl+Enter':targets.length+' 人に依頼'
}
function mention(k){
 if(!targets.includes(k))targets.push(k)
 if(v.can_research&&$('mode').value==='share'&&person(k).kind==='agent')$('mode').value='ask'
 $('suggest').hidden=true;drawTargets()
}
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('modal').open)$('app').classList.remove('nav','info')})
const body=$('body')
body.oninput=()=>{
 if(body.value==='/'){$('suggest').innerHTML=btn('commands','/ コマンド一覧')+btn('startSplit','/fork 分身を作る');$('suggest').hidden=false;picks=[];return}
 let q=body.value.slice(0,body.selectionStart).match(/[@＠]([^\s@＠、。]*)$/u)?.[1]
 const lead=v.me.owner?[{who:'135himiko'}]:[]
 picks=q===undefined?[]:[...lead,...pool()].filter(m=>match(person(m.who).name,q)||(m.who==='135himiko'&&match(m.who,q))).slice(0,6)
 $('suggest').innerHTML=picks.map(m=>row(m.who,'insert')).join('');$('suggest').hidden=!picks.length
 body.style.height='auto';body.style.height=Math.min(230,body.scrollHeight)+'px'
}
body.onkeydown=e=>{
 if(e.key==='Escape')$('suggest').hidden=true
 if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)&&!e.isComposing){e.preventDefault();$('compose').requestSubmit()}
 else if(e.key==='Tab'&&picks.length&&!$('suggest').hidden){e.preventDefault();click('insert',picks[0].who)}
}
$('mode').onchange=drawTargets
$('upload').onchange=async e=>{
 let f=e.target.files[0];if(!f)return
 const form=new FormData();form.append('file',f);const dest=p
 $('send').disabled=true
 try{let x=await api('upload?p='+p,form);if(p===dest){asset=x.id;drawTargets();toast('プロジェクトに保存しました。AIには本文のみ送信します。')}}catch(e){toast(e.message)}finally{e.target.value='';$('send').disabled=false}
}
$('compose').onsubmit=async e=>{
 e.preventDefault();if(busy||$('send').disabled)return
 busy=true
 try{
 let content=body.value.trim()||(asset?'ファイル共有':'')
 if(!content)throw Error('本文を入力してください')
 let parts,cmd=content.match(/^\/(\w+)(?:\s+|$)/)
 if(cmd){
 const name=cmd[1]
 if(['help','people','jobs','notes','quests','search'].includes(name)){body.value='';$('suggest').hidden=true;return name==='help'?commands():click(name,'')}
 if(!['fork','ask','work'].includes(name)||!(name==='fork'?v.me.owner:v.can_research))throw Error('/help で利用できる操作を確認してください')
 content=content.slice(cmd[0].length)
 if(name==='fork'){
 const what=content.match(/^[@＠]([^\s]+)\s+([\s\S]+)$/)
 const agent=what&&v.person.find(t=>t.name===kana(what[1])&&t.kind==='agent')
 if(!agent||asset||quote.length)throw Error('/fork @名前 作業1 | 作業2 の形式で、添付と引用を外して入力してください')
 parts=what[2].split(/[|｜]/).map(x=>x.trim());targets=[agent.id]
 }else $('mode').value=name
 }
 if(!parts)for(const m of content.matchAll(/[@＠]([ァ-ヺーぁ-ゖ]+)/gu)){
 let x=pool().find(x=>person(x.who).name===kana(m[1]));if(x&&!targets.includes(x.who))targets.push(x.who)
 }
 let mode=$('mode').value
 if(mode==='share'&&quote.length)content+='\n\n'+quote.map(k=>{let x=find('message',k);return x.author+' より引用\n'+x.body}).join('\n')
 let d={c,mode,targets,body:content,blob:asset,parent:root,artifact:$('artifact').value,fork:$('fork').checked,hints:$('hints').checked,context:$('history').checked?'thread':'blind',references:quote}
 if(parts)d={parts,who:targets[0],c,parent:root,artifact:$('artifact').value}
 let sig=JSON.stringify(d)
 if(stamp!==sig||!sendId)sendId=crypto.randomUUID()
 stamp=sig
 let res=await act(parts?'split':'post',{...d,nonce:sendId})
 root=''
 reset();body.style.height='';await load(p,true)
 }catch(e){toast(e.message)}finally{busy=false}
}
function filter(title,arr,fn,more=''){
 modal(title,more+(arr.some(x=>x.profile?.lab)?'<select id="lab"><option value="">すべての研究室</option>'+[...new Set(arr.map(x=>x.profile?.lab).filter(Boolean))].map(t=>'<option>'+esc(t)+'</option>').join('')+'</select>':'')+'<input id="query" placeholder="検索…" type="search" style="width:100%;margin:10px 0"><div id="results" class="list"></div>')
 const draw=()=>$('results').innerHTML=join(arr.filter(x=>(!$('lab')?.value||x.profile?.lab===$('lab').value)&&match(JSON.stringify(x),$('query').value)).map(fn))
 if($('lab'))$('lab').onchange=draw;$('query').oninput=draw;draw();$('query').focus()
}
const close=()=>$('modal').close()
async function refresh(op,d){await act(op,d);close();await load()}
async function click(a,id){
 if(a==='quests'||/^q[A-Z]/.test(a))return studyAction(a,id)
 if(a==='mother'||(a==='person'&&id==='135himiko'))return v.me.owner?motherPanel():modal('135himiko','研究都市の統括コンピュータ · Astra high')
 if(['briefing','commits','sync','evidence','cite','unarchive','forget'].includes(a))return discovery(a,id)
 if(a==='github'||a.startsWith('gh'))return github(a,id)
 if(a==='archives'){
 const days=v.system?.archive_days
 return filter('保管したログ',v.archives.map(t=>({...t,...find('message',t.root)})),t=>btn('restore',esc(t.author)+' · '+dt(t.created)+'<p>'+esc(t.body)+'</p>原文を復元',t.root,'card'),'<p>'+ (v.me.owner?(days?'自動保管 · 最終更新から'+days+'日後':'自動保管はオフ'):'')+'　検索対象は先頭160文字です。復元後は7日間以上、全文を手元に保持します。</p>')
 }
 const item=['restore','thread','goto','memo','quote'].includes(a)?find('message',id):null
 const original=item?(item.parent||id):a==='job'?find('job',id)?.root:null
 if(original&&v.archives.some(t=>t.root===original)){
 const projectId=p
 await api('restore-thread',{p,root:original})
 if(projectId!==p)return
 await load()
 }
 if(a==='restore')return click('goto',id)
 const owner=v.me.owner, x=person(id),m=mem(id),z=find('profiles',id)
 if(a==='commands')return commands()
 if(a==='startSplit'){close();body.value='/fork @'+(targets.length?person(targets[0]).name+' ':'');body.focus();body.oninput();return}
 if(a==='close')return close()
 if(a==='menu'||a==='showright'){
  const cls=a==='menu'?'nav':'info'
  $('app').classList.remove(cls==='nav'?'info':'nav')
  return $('app').classList.toggle(cls)
 }
 if(a==='dismiss'){ $('app').classList.remove('nav','info');return }
 $('app').classList.remove('nav','info')
 if(a==='projects')return modal('プロジェクト',v.projects.map(t=>btn('switch',esc(t.name)+(p===t.id?' ✓':''),t.id,'row')).join('')+(owner?btn('createProject','＋ 新規プロジェクト','','primary'):''))
 if(a==='switch'){close();return load(id,true)}
 if(a==='channel'||a==='back'||a==='thread'||a==='goto'){
 close();let item=find('message',id);root=a==='thread'?id:''
 c=a==='channel'?id:item?.c||c;rememberView();render(a==='channel');if(a==='thread')body.focus({preventScroll:true});if(a==='goto')$('m'+id)?.scrollIntoView();return
 }
 if(a==='expand'){expanded.has(id)?expanded.delete(id):expanded.add(id);return render()}
 if(a==='options'){$('options').hidden=!$('options').hidden;return}
 if(a==='quote'){quote=quote.includes(id)?quote.filter(k=>k!==id):[...quote,id];return render()}
 if(a==='remove'){asset='';return drawTargets()}
 if(a==='drop'){targets=targets.filter(k=>k!==id);body.value=body.value.replaceAll('@'+x.name+' ','');return drawTargets()}
 if(a==='insert'||a==='mention'){
 close();if(a==='insert'){let n=body.selectionStart;body.setRangeText('@'+x.name+' ',body.value.slice(0,n).search(/[@＠][^\s@＠]*$/),n,'end')}
 mention(id);body.focus();return
 }
 if(a==='people'||a==='pick'||a==='directory'){
 const all=a!=='people'
 return filter(all?'都市全体':a==='pick'?'メンション':'メンバー',(a==='pick'&&owner?[{who:'135himiko'},...pool()]:pool()).map(t=>person(t.who)).filter(t=>all||mem(t.id)).map(t=>({...t,role:role(t.id),profile:find('profiles',t.id)})),t=>row(t.id,a==='pick'?'mention':'person',mem(t.id)?'':'＋'),a==='people'?btn('directory','都市全体から呼ぶ')+(owner?btn('editPerson','＋ 人間・AIを追加'):''):'')
 }
 if(a==='memory')return form('引き継ぎ · '+x.name,'memory',[['body','この案件で継続する決定・制約・残課題（共有）',v.memory.find(t=>t.who===id)?.body,'area']],{who:id})
 if(a==='person')return modal('@'+x.name,`<p class="portrait-head">${ava(id)} ${esc(role(id))} ${tag(x.kind==='agent'?'AI':'人間')} ${owner?tag(service(m?.service||v.guest_service)?.name):''}</p>`+(z?`<small>架空の研究員 · ${esc(z.lab)}</small><h2>${esc(z.full)}　${esc(z.age)}歳 · ${esc(z.base)}</h2><p>${esc(z.bio)}</p><p>${esc(z.story)}</p><h3>判断と対話</h3><p>${esc(z.habit)}</p><blockquote>「${esc(z.voice)}」</blockquote>`:'')+`<p>${esc(x.brief??z?.lens)}</p>`+(m||x.kind==='agent'?btn('mention','@ 呼び出す',id,'primary'):'')+(owner&&x.kind?(id!=='owner'?btn('membership',m?'担当・所属の変更':'固定メンバーに追加',id):'')+btn('editPerson','プロフィール編集',id)+(x.kind==='agent'?btn('memory','引き継ぎ',id):''):'')+(x.kind==='agent'?experiences(id):''))
 if(a==='emoji')return modal('リアクション',['👍','🔍','❤️','✅'].map(t=>btn('react',t,id+':'+t)).join(''))
 if(a==='react'){let [k,value]=id.split(':');return refresh('react',{id:k,value})}
 if(a==='search')return openExplorer()
 if(a==='assets')return modal('共有ファイル',join(v.asset.slice().reverse().map(t=>media(t.id))))
 if(a==='hash')return modal('SHA-256','<pre>'+esc(find('asset',id).sha)+'</pre>')
 if(a==='timestamp'){let t=document.querySelector(`[src="/files/${id}"]`);body.value+=find('asset',id).name+' '+t.currentTime.toFixed(2)+'秒 ';close();return}
 if(a==='account')return modal(person(v.me.who).name,btn('logout','ログアウト'))
 if(a==='logout'){await api('logout',{});location.reload();return}
 return manage(a,id)
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-a]');if(b)click(b.dataset.a,b.dataset.id).catch(err=>toast(err.message))})
$('entry').onsubmit=async e=>{e.preventDefault();try{await api('login',{token:$('secret').value.trim()});$('secret').value='';await load()}catch(e){$('error').textContent=e.message}}
async function init(){
 const callback=new URLSearchParams(location.search)
 const key=new URLSearchParams(location.hash.slice(1)).get('boot')
 history.replaceState(null,'',location.pathname+(preferred?'?p='+encodeURIComponent(preferred):''))
 try{if(key)await api('login',{token:key});await load(callback.get('p')||undefined)}catch(e){$('login').hidden=false;if(key||!e.message.includes('ログイン'))$('error').textContent=e.message}
 if(v?.me.owner&&callback.has('code')&&callback.has('state')){
 try{await gh('exchange',{state:callback.get('state'),code:callback.get('code')});await github('github')}catch(e){toast(e.message)}
 }
 setInterval(()=>{if(v&&!switching&&!busy&&!$('modal').open&&!document.hidden)load().catch(e=>toast(e.message))},3500)
}
init()
function form(title,op,fields,data={},then){
 let inputs=fields.map(([key,label,x='',type='text'])=>{
 let t=`name="${key}"`
 return `<label class="${type==='check'?'flex':''}">${esc(label)}`+(Array.isArray(type)?`<select ${t}>`+type.map(item=>{let [k,l]=Array.isArray(item)?item:[item,item];return `<option value="${esc(k)}" ${k===x?'selected':''}>${esc(l)}</option>`}).join('')+'</select>':type==='area'?`<textarea ${t}>${esc(x)}</textarea>`:type==='check'?`<input type="checkbox" ${t} ${x?'checked':''}>`:`<input ${t} type="${type}" value="${esc(x)}">`)+'</label>'
 }).join('')
 modal(title,`<form id="fields" class="fields">${inputs}<button class="primary">保存</button></form>`)
 $('fields').onsubmit=async e=>{
 e.preventDefault()
 let f=e.target,save=f.querySelector('.primary')
 save.disabled=true
 try{
 let d=Object.fromEntries(new FormData(f))
 for(let x of f.querySelectorAll('input[type=checkbox]'))d[x.name]=x.checked
 if(op==='note'){
  d.responses=new FormData(f).getAll('response');delete d.response
  if(d.confidence==='')delete d.confidence
  else d.confidence=Number(d.confidence)
 }
 let r=await act(op,{...data,...d});close()
 await load(op==='project'?r.id:p)
 if(then)await then(r)
 }catch(err){toast(err.message)}finally{save.disabled=false}
 }
}
function manage(a,id){
 const o=v.me.owner
 const srvs=(v.service||[]).map(s=>[s.id,s.name+(s.enabled?'':' (停止)')])
 if(a==='approvals'||a.startsWith('decision'))return approvals(a,id)
 if(a==='autonomy')return form('研究員の自律権限','autonomy',[['enabled',project.name+' の研究員にチャンネル作成・依頼・添付・知見検索・自身の記憶と定期実行の管理を許可。OFFにすると研究員の定期実行は停止します。管理権限は付与しません。',v.autonomy,'check']])
 if(a==='startup'){
 if(!o)return toast('自動承認中です。変更はオーナーのみです')
 form('起動・承認モード · 都市全体','startup',[['current','現在の実行で自動承認（YOLO）',v.yolo,'check'],['default','次回以降の起動時も自動承認',v.default_yolo,'check']])
 $('fields').insertAdjacentHTML('afterbegin','<p>オフなら手動承認。オンにすると新規の判断依頼が自動承認され、後続作業が実行されます。認証やCLIの権限は変わりません。既存の保留分は手動です。</p>')
 $('fields').addEventListener('submit',e=>{let f=e.target.elements;if((f.current.checked||f.namedItem('default').checked)&&!confirm('都市全体で自動承認を有効にしますか？')){e.preventDefault();e.stopImmediatePropagation()}},true)
 return
 }
 if(a==='rate'){
 form('派生レート · 都市全体','rate',[['limit','上限件数（-1 は無制限、0〜5000）',v.rate.limit,'number'],['seconds','集計する秒数（1〜86400）',v.rate.seconds,'number']])
 $('fields').insertAdjacentHTML('afterbegin','<p>この時間内の分身・研究員への相談・自動承認からの再開を合計します。上限に達した派生依頼は実行されず、自動承認は手動判断に戻ります。通常投稿と手動承認は続けられます。</p>')
 return
 }
 if(a==='createProject')return form('新しいプロジェクト','project',[['name','名前']])
 if(a==='newChannel')return form('チャンネルを追加','channel',[['name','名前'],['topic','トピック']],{},r=>click('channel',r.id))
 if(a==='settings')return form('プロジェクト設定','settings',[['name','名前',project.name],['slots','並列上限 1〜32',project.slots,'number'],['paused','停止する（待機中と実行中も中止）',project.paused,'check']])
 if(a==='audit')return filter('操作履歴',v.audit.slice().reverse(),t=>`<p>${dt(t.created)} ${esc(person(t.who).name)} · ${esc(t.session)} ${tag(t.action)} <small>${esc(t.subject)}</small></p>`)
 if(a==='editPerson'){
 let x=id?person(id):{}
 return form('都市共通プロフィール','person',[...(id?[]:[['kind','種類','human',[['human','人間'],['agent','AI']]]]),['name','表示名',x.name],['role','専門',x.role],['brief','補助ヒント（任意）',x.brief,'area'],['color','色',x.color||'#168473','color']],{id})
 }
 if(a==='membership')return form(person(id).name+' · '+project.name,'member',[['role','このプロジェクトでの担当',role(id)],...(person(id).kind==='agent'?[['service','実行サービス（変更で定期実行停止）',mem(id)?.service||'local',srvs]]:[]),['active','固定メンバー（解除でキー失効・タスク停止）',true,'check']],{who:id})
 return tasks(a,id)
}
function tasks(a,id){
 const o=v.me.owner,j=find('job',id),n=v.note.filter(x=>x.id===id).at(-1)
 if(a==='notes')return filter('知見ノート',v.note.slice().reverse().filter((x,i,r)=>r.findIndex(t=>t.id===x.id)===i),x=>btn('note',esc(x.title)+' · v'+x.version+studyBadge(x),x.id,'row'),btn('write','＋ 新規ノート')+btn('searchNotes','ノート横断検索'))
 if(a==='searchNotes')return openExplorer(true)
 if(a==='note')return modal(n.title,btn('write','共同改訂',id)+v.note.filter(t=>t.id===id).reverse().map(studyHistory).join(''))
 if(a==='memo'||a==='write'){
 let t=a==='memo'?find('message',id):n
 return writeNote(t,n,a==='memo')
 }
 if(a==='jobs')return filter('タスク',v.job.slice().reverse().map(t=>({...t,name:person(t.who).name+forkLabel(t.id)})),t=>btn('job',state(t)+' '+esc(t.name)+' · '+esc(t.artifact)+'<p>'+esc(t.request.slice(0,120))+'</p>',t.id,'card'))
 if(a==='job'){
 let b=v.branch.find(t=>t.job===id),active=['queued','running'].includes(j.state)
 return modal(person(j.who).name+forkLabel(id)+' · '+j.artifact,state(j)+btn('evidence','根拠',[p,'job',id,0].join('/'))+btn('goto','依頼を表示',j.root)+`<p>${esc(j.origin)} · ${esc(j.session)} · ${esc(b?.mode)} · ${dt(j.created)}</p><small>${esc(j.attempt||j.service)} · 期限 ${dt(j.deadline)}</small><div class="copy">${md(j.request)}</div>`+v.delegation.filter(t=>t.job===id).map(t=>`<p>${tag(t.model)} ${esc(t.task)} · ${esc(t.status)}</p>`).join('')+`<div class="copy">${md(j.result)}</div>`+v.judgment.filter(t=>t.job===id).map(t=>`<p>${tag(t.verdict)} ${esc(t.reason)}</p>`).join('')+(active&&(j.who===v.me.who||o)&&(!o||service(j.service)?.driver==='manual')?(j.session===v.me.session&&j.deadline>Date.now()/1000?btn('complete','報告',id):btn('claim','担当を引き受ける',id)):'')+(o?(active?btn('cancel','停止',id):btn('retry','再依頼',id))+(j.state==='done'?btn('judge','判定',id,'primary'):''):''))
 }
 if(a==='claim')return refresh('claim',{id}).then(()=>tasks('job',id))
 if(a==='complete')return form('報告','complete',[['result','結果','','area']],{id,gen:j.gen,report:crypto.randomUUID()})
 if(a==='cancel')return refresh('cancel',{id})
 if(a==='retry')return form('新しい依頼（本文のみ）','retry',[['artifact','対象版',j.artifact]],{id})
 if(a==='judge')return form('判定 · '+j.artifact,'judge',[['verdict','判定','',[['pass','合格'],['fail','不一致']]],['reason','根拠','','area']],{id,artifact:j.artifact})
 return settings(a,id)
}