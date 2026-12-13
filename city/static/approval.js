function approvals(a,id){
  const items=v.approval||[]
  const pendingText='この判断が必要な作業だけが保留になります。他の作業は続行できます。'
  const badge=x=>x.state==='pending'?tag('判断待ち','hot'):x.state==='approved'?tag('承認済み','good'):tag('却下')
  const info=x=>{
    const j=find('job',x.job)
    const channel=find('channel',j?.c||find('message',x.root)?.c)
    const parts=['@'+person(x.who).name+forkLabel(x.job)]
    if(channel)parts.push('#'+channel.name)
    if(j?.artifact)parts.push(j.artifact)
    parts.push(dt(x.created))
    return esc(parts.join(' · '))
  }
  if(a==='approvals'){
    const pending=items.filter(x=>x.state==='pending').sort((x,y)=>x.created-y.created)
    const decided=items.filter(x=>x.state!=='pending').sort((x,y)=>y.created-x.created)
    const group=(title,rows)=>`<h3>${title}　${rows.length} 件</h3><div class="list">${join(rows.map(x=>
      btn('decision',`<span class="space"><small>${info(x)}</small>
        <span style="display:block;overflow-wrap:anywhere">${esc(x.question.slice(0,160))}${x.question.length>160?'…':''}</span></span>
        ${badge(x)} ›`,x.id,'row')
    ))}</div>`
    return modal('承認依頼 · '+project.name,`<p>${pendingText}</p>`+group('判断待ち',pending)+group('判断済み',decided))
  }
  const item=items.find(x=>x.id===id)
  if(!item)throw Error('このプロジェクトに該当する承認依頼がありません。')
  const pending=item.state==='pending'
  const next=find('job',item.followup)
  const section=(title,value)=>`<div class="card"><h3>${title}</h3><div class="copy">${esc(value||'記載なし')}</div></div>`
  const detail=`<div class="bar wrap">${btn('approvals','← 承認依頼一覧','','link')}${badge(item)}</div>
    <small>${info(item)}</small>
    ${section('確認したいこと',item.question)}
    ${section('担当者の提案',item.proposal)}
    ${section('承認後に再開する依頼',item.resume)}
    <div class="flex wrap">
      ${find('message',item.root)?btn('goto','元のスレッド',item.root,'link'):''}
      ${find('job',item.job)?btn('job','元のタスク',item.job,'link'):''}
    </div>`
  if(!pending){
    const result=next?btn('job','再開したタスクを見る　'+state(next),next.id,'link'):''
    return modal('判断の記録',detail+section('オーナーの理由・追加指示',item.reason)+result)
  }
  const effects=`<div class="block">${pendingText}<br>承認すると上記の依頼を自動で実行待ちに追加します。承認操作そのものが外部サービスやファイルを変更することはありません。却下した場合、依頼は再開しません。どちらの判断でも理由と追加指示は元のスレッドに投稿されます。</div>`
  if(!v.me.owner)return modal('承認依頼',detail+effects+'<p>オーナーの判断を待っています。</p>')
  form('判断','decide',[
    ['verdict','判断','approved',[['approved','承認'],['rejected','却下']]],
    ['reason','理由・追加指示（必須・2000文字まで）','','area']
  ],{id},()=>approvals('decision',id))
  const fields=$('fields')
  fields.insertAdjacentHTML('beforebegin',detail+effects)
  const submit=fields.querySelector('.primary')
  const verdict=fields.elements.namedItem('verdict')
  const reason=fields.elements.namedItem('reason')
  const update=()=>{
    const approve=verdict.value==='approved'
    submit.textContent=approve?'承認して実行待ちに追加':'却下して理由を投稿'
    reason.placeholder=approve?'再開にあたって担当者に伝える条件や指示':'却下する理由を記入してください'
    reason.required=true
    reason.maxLength=2000
  }
  verdict.onchange=update
  update()
}
