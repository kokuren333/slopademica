const gh=(op,d={})=>api('github',{op,p,...d})
let gitStatus,gitReview
function outbound(url,label){return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`}
async function github(a,id){
 if(!v.me.owner)return
 if(a==='github'){
 const x=gitStatus=await gh('status'),r=x.repo
 const header='<div class="flex"><img width="42" height="42" src="/static/135himiko.png" alt=""><b>135himiko</b><a download href="/static/135himiko.png">App用ロゴを保存</a></div><p>プロジェクト　'+esc(project.name)+'</p>'
 if(!x.slug)return modal('GitHub App を作る',header+`<p>自分専用の非公開Appを登録します。GitHub で作成後、この画面に戻ると署名鍵をサーバーに保存します。</p><div class="block">必要な権限　Contents と Pull requests の読み書き<br>Webhook なし · 既定ブランチへの直接書き込みなし</div><p><label>組織名（個人の場合は空欄）<input id="org"></label></p>`+btn('ghRegister','GitHub の登録画面へ','','primary'))
 const counts={}
 const list=x.work.map(w=>{
 const j=find('job',w.job)
 if(!j)return ''
 for(const who of JSON.parse(w.authors))counts[who]=(counts[who]||0)+1
 return `<div class="card"><b>${esc(w.title)}</b> ${state(j)}<br><small>${esc(w.repo+' / '+w.path)} · ${esc(person(j.who).name)}</small><br>${btn('goto','会話',j.root)} ${w.sha?outbound('https://github.com/'+w.repo+'/pull/'+w.pr,'PR #'+w.pr)+'　'+outbound('https://github.com/'+w.repo+'/commit/'+w.sha,w.sha.slice(0,8)):r?.repo===w.repo&&j.state==='done'?btn('ghReview','差分を確認',w.job,'link'):''}</div>`
 }).join('')
 const install=outbound('https://github.com/apps/'+x.slug+'/installations/new','GitHub でインストール')
 const tools=r?`<div class="card">${tag(r.private?'非公開':'公開',r.private?'good':'hot')} <b>${esc(r.repo)}</b><p>${btn('ghWork','＋ 作業を依頼','','primary')} ${btn('ghRemove','接続を解除')}</p></div>`:`<p>GitHub で「Only select repositories」を選び、許可するリポジトリを指定します。初回コミットがあるものを選んでください。</p><label>接続先 <input id="repo" placeholder="${esc(x.owner)}/repo"></label> ${btn('ghLink','接続','','primary')}`
 modal('GitHub',header+`<p>${esc(x.slug)}[bot] · ${install}</p>`+tools+'<h3>貢献したコミット</h3>'+Object.entries(counts).map(([k,n])=>tag(person(k).name+' · '+n)).join(' ')+'<h3>変更履歴</h3>'+(list||'まだありません'))
 return
 }
 if(a==='ghRegister'){
 let x=await gh('register',{org:$('org').value.trim()})
 let f=document.createElement('form');f.method='POST';f.action=x.url+'?state='+encodeURIComponent(x.state)
 let h=document.createElement('input');h.type='hidden';h.name='manifest';h.value=JSON.stringify(x.manifest);f.append(h);document.body.append(f);f.submit();return
 }
 if(a==='ghLink'){await gh('link',{repo:$('repo').value.trim()});return github('github')}
 if(a==='ghRemove'){if(confirm('この案件の接続を解除しますか？ GitHub側のインストールは残ります。')){await gh('unlink');return github('github')}return}
 const repo=gitStatus.repo.repo
 if(a==='ghWork'){
 const people=v.person.filter(x=>x.kind==='agent').map(t=>`<option value="${esc(t.id)}">${esc(t.name+' · '+role(t.id)+' · '+(service(mem(t.id)?.service||v.guest_service)?.name||''))}</option>`).join('')
 modal('変更を依頼',`<p>${esc(repo)} · #${esc(find('channel',c).name)}</p><div class="fields"><label>担当者<select id="ghWho">${people}</select></label><label>パス（1行1ファイル・最大20本）<textarea id="ghPath" placeholder="src/example.py&#10;tests/test_example.py"></textarea></label><label>コミット件名<input id="ghTitle"></label><label>変更の目的<textarea id="ghRequest"></textarea></label><small>指定ファイルが担当モデルに送られ、回答はチャンネルで共有されます。配信試験ではコードが作成されません。</small>${btn('ghSend','内容を確認して依頼','','primary')}</div>`)
 return
 }
 if(a==='ghSend'){
 if(!confirm('指定ファイルを担当者とその接続先モデルに共有してよいですか？'))return
 const x=await gh('work',{c,who:$('ghWho').value,paths:$('ghPath').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),title:$('ghTitle').value,request:$('ghRequest').value,confirm_repo:repo})
 close();await load();return click('goto',x.id)
 }
 if(a==='ghReview'||a==='ghUpdate'){
 const j=find('job',id)
 const coauthors=a==='ghUpdate'?[...document.querySelectorAll('[name=coauthor]:checked')].map(x=>x.value):[]
 const review=await gh('preview',{job:id,coauthors})
 if(review.sha)return github('github')
 gitReview={job:id,coauthors,signature:review.signature}
 const peers=v.job.filter(t=>t.root===j.root&&t.who!==j.who&&t.state==='done'&&person(t.who).kind==='agent')
 const options=peers.map(t=>`<label><input type="checkbox" name="coauthor" value="${esc(t.id)}" ${coauthors.includes(t.id)?'checked':''}>${esc(person(t.who).name)}</label>`).join('')
 modal('差分を確認',`<p>${tag(gitStatus.repo.private?'非公開':'公開','hot')} ${esc(repo)}<br>${esc(review.branch)}</p><p>${esc(review.authors.map(x=>x.name).join(' · '))}</p>${options?options+btn('ghUpdate','共同作者を反映',id):''}<pre>${esc(review.diff)}</pre><details><summary>変更後の全文</summary><pre>${esc(review.content)}</pre></details><p>機密情報や意図しない変更がないか確認してください。新しいブランチにコミットし、ドラフトPRを作ります。自動マージは行いません。</p>${btn('ghPublish','ブランチに送信してPR作成',id,'primary')}`)
 $('modal').querySelectorAll('[name=coauthor]').forEach(x=>x.onchange=()=>{$('modal').querySelector('[data-a=ghPublish]').disabled=true})
 return
 }
 if(a==='ghPublish'&&gitReview?.job===id&&confirm(repo+' にこの変更を送信しますか？')){
 await gh('publish',gitReview);gitReview=null;return github('github')
 }
}