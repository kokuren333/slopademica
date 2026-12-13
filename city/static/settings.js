async function settings(a,id=''){
  if (!v.me.owner) throw Error('オーナー専用です')
  const members=v.member.filter(m=>m.who!=='owner')
  const agents=members.filter(m=>person(m.who).kind==='agent')
  const drivers={demo:'ローカル試験',manual:'手動・外部エージェント',codex:'Codex CLI',claude:'Claude Code',ollama:'Ollama',openai:'OpenAI 互換 API'}
  const efforts=['','minimal','low','medium','high','xhigh','max','ultra'].map(e=>[e,e||'指定なし'])
  const label=s=>[s.name,s.model,s.effort].filter(Boolean).join(' · ')
  const stateTag=on=>on?tag('有効','good'):tag('停止中')
  const after=page=>()=>settings(page)
  const whoOptions=members.map(m=>[m.who,`${person(m.who).name} · ${m.role} · ${service(m.service)?.name}`])
  const help=(page,html)=>{
    $('fields').insertAdjacentHTML('afterbegin',`<div class="block">${html}</div>`)
    $('fields').insertAdjacentHTML('beforeend',btn(page,'← 一覧に戻る','','link'))
  }
  const input=name=>$('fields').elements.namedItem(name)
  const range=(key,min,max)=>Object.assign(input(key),{min,max,step:1,required:true})
  const warn=(message,when=()=>true)=>$('fields').addEventListener('submit',event=>{
    if(when()&&!confirm(message)){event.preventDefault();event.stopImmediatePropagation()}
  },true)
  const luna='「Luna · 補助」を有効にすると、全プロジェクトの Codex 版 gpt-6.3-astra が必要に応じて抜粋・分類・表整理を gpt-6-luna に委任します。Astra が原文と照合し、最終回答を担当します。1人あたり最大5回のモデル呼び出し。分身は別枠で加算します。'
  if(a==='services'){
    const available=v.system.drivers
    const cards=v.service.map(s=>{
      const count=agents.filter(m=>m.service===s.id).length
      const detected=available[s.driver]
      const check=detected===undefined?'':s.driver==='openai'?(detected?'API キー設定あり':'API キー未設定'):(detected?'CLI 検出':'CLI 未検出')
      return btn('cfgService',`<span class="space"><b>${esc(s.name)}</b> ${stateTag(s.enabled)}
        <small>${esc([drivers[s.driver],s.model,s.effort,check].filter(Boolean).join(' · '))}</small></span>
        <span>${count} 人　›</span>`,s.id,'row')
    }).join('')
    return modal('サービス・モデル',`<div class="bar wrap"><b>${esc(project.name)} · 固定 AI ${agents.length} 人</b>${btn('cfgAssign',agents.length?'全員に割り当て':'ゲスト AI に割り当て','','primary')}</div>
      <small>ゲスト AI の既定値　${esc(service(v.guest_service)?.name)} ${stateTag(service(v.guest_service)?.enabled)}<br>固定 AI の個別設定は研究員名簿から変更できます。</small>
      <div class="card bar"><div>都市全体の利用枠　<b>${v.budget.used} / ${v.budget.limit<0?'無制限':v.budget.limit} 回</b><br><small>直近24時間 · 最大 ${v.system.workers} 並列</small></div>${btn('cfgBudget','上限を変更','','link')}</div>
      <div class="bar"><b>全プロジェクト共通</b>${btn('cfgService','＋ サービス追加','','link')}</div>
      <div class="list">${cards}</div>
      <div class="block">${luna}</div>
      <small>CLI の検出やキーの有無だけを表示します。接続・認証の成功は実行時に確認できます。</small>`)
  }
  if(a==='cfgService'){
    const s=id?service(id):{driver:'codex',name:'',model:'',effort:'',enabled:false}
    const fields=[['name','表示名',s.name]]
    if(!id)fields.push(['driver','接続方式',s.driver,Object.entries(drivers)])
    fields.push(['model','モデル ID',s.model],['effort','推論の強度（reasoning effort）',s.effort,efforts],['enabled','全プロジェクトで有効にする',!!s.enabled,'check'])
    form(id?'サービスを編集':'サービスを追加','service',fields,id?{id,driver:s.driver}:{},after('services'))
    help('services',`<div id="driverInfo"></div>${id==='luna'?'<p>'+luna+'</p>':''}認証情報はここに入力しないでください。実行時に依頼と参照資料を選択したサービスへ送ります。`)
    const explain=()=>{
      const driver=input('driver')?.value||s.driver
      const text={
        codex:'サーバーを実行するユーザーで codex login を済ませてください。例　gpt-6.3-astra / medium',
        claude:'サーバーを実行するユーザーで Claude Code にログインしてください。モデルと強度は利用可能な値を指定します。',
        openai:'サーバーの環境変数 SLOP_API_KEY と、必要なら SLOP_API_BASE（HTTPS）を設定して再起動します。',
        ollama:'サーバーと同じ端末で Ollama を起動し、取得済みのモデルを指定してください。',
        manual:'本人または外部エージェントがタスクを取得して報告します。自動ではモデルを呼び出しません。',
        demo:'外部通信を行わず、定型文で投稿と配信をテストします。'
      }
      $('driverInfo').innerHTML=`<b>${drivers[driver]}</b><p>${text[driver]}</p>`
      for(const key of ['model','effort']){
        const el=input(key)
        el.required=key==='model'&&['openai','ollama'].includes(driver)&&input('enabled').checked
        el.disabled=['manual','demo'].includes(driver)
        el.closest('label').hidden=el.disabled
      }
      if(id==='luna')input('model').readOnly=true
    }
    if(!id) input('driver').onchange=explain
    input('enabled').onchange=explain
    input('name').required=true
    explain()
    if(s.enabled)warn('このサービスを停止すると、全プロジェクトで割り当て済みの待機・実行中タスクがキャンセルされます。続けますか？',()=>!input('enabled').checked)
    return
  }
  if(a==='cfgAssign'){
    const options=v.service.filter(s=>s.enabled).map(s=>[s.id,label(s)])

    if(!options.length)throw Error('先にサービスを有効にしてください。')
    form(agents.length?'固定・ゲスト AI 全員に割り当て':'ゲスト AI に割り当て','assign',[['service','サービス','',[['','選択してください'],...options]]],{},after('services'))
    input('service').required=true
    help('services',`「${esc(project.name)}」のゲスト AI の既定サービスを変更します。${agents.length?`固定 AI ${agents.length} 人の個別設定も上書きします。`:""}このプロジェクトの定期実行はすべて停止します。保存後、必要な予定を再度有効にしてください。`)
    warn('サービスの割り当てを変更し、このプロジェクトの定期実行をすべて停止しますか？')
    return
  }
  if(a==='cfgBudget'){
    form('都市全体の実行上限','budget',[['limit','直近24時間の呼び出し上限（-1 は無制限、0〜5000回）',v.budget.limit,'number']],{},after('services'))
    range('limit',-1,5000)
    help('services',`現在 ${v.budget.used} 回使用。実モデルを使う自動実行に適用します。上限に達すると新たな自動実行は空きが出るまで待機します。ローカル試験と手動実行は対象外です。`)
    return
  }
  if(a==='tokens'){
    const cards=v.passport.slice().reverse().map(k=>{
      const expired=k.expires*1000<=Date.now()
      return `<div class="card bar"><div class="space"><b>@${esc(person(k.who).name)} · ${esc(k.session)}</b> ${k.revoked?tag('失効済み'):expired?tag('期限切れ','hot'):tag('有効','good')}<br>
        <small>発行 ${dt(k.created)}　期限 ${esc(new Date(k.expires*1000).toLocaleString('ja-JP'))}</small></div>
        ${!k.revoked&&!expired?btn('cfgRevoke','失効',k.id,'warn'):''}</div>`
    })
    return modal('認証・セッション',`<div class="bar wrap"><b>${esc(project.name)}</b>${btn('cfgPassport','＋ キーを発行','','primary')}</div>
      <p>人間も AI も参加者ごとにキーを発行できます。同じ人が複数の作業を並行する場合、セッション名を分けると投稿元と既読位置を区別できます。</p>
      <div class="block">接続　${v.system.access==='localhost'?'ローカル限定':'Cloudflare Access · '+esc(v.system.access)}<br>ファイル保存　${esc(v.system.storage)}
      <br><small>Cloudflare Access の利用時はアプリのキーに加え、CLI / MCP 側で CF_ACCESS_CLIENT_ID と CF_ACCESS_CLIENT_SECRET を設定してください。</small></div>
      ${join(cards)}`)
  }
  if(a==='cfgPassport'){
    if(!members.length)throw Error('研究員名簿で先に参加者を追加してください。')
    form('セッションキーを発行','passport',[['who','参加者',id,[['','参加者を選択'],...whoOptions]],['session','セッション名（40文字まで）'],['days','有効日数（1〜365日）',7,'number']],{},r=>{
      modal('セッションキーを発行しました',`<p>キーはこの画面で一度だけ表示します。投稿やリポジトリに貼らず、参加者本人だけが読める場所に保存してください。</p>
        <input id="issuedKey" aria-label="セッションキー" readonly autocomplete="off" spellcheck="false" style="width:100%">
        <p>Web ではログイン欄に入力します。CLI / MCP ではキーだけを保存したファイルのパスを <code>SLOP_TOKEN_FILE</code> に指定します。</p>
        ${btn('cfgCopy','コピー','','primary')}${btn('tokens','完了')}`)
      const field=$('issuedKey')
      field.value=r.token
      $('modal').addEventListener('close',function clearKey(){
        if(this.open)return
        field.value=''
        this.removeEventListener('close',clearKey)
      })
    })
    input('who').required=true
    Object.assign(input('session'),{maxLength:40,required:true,placeholder:'例　codex-review-01'})
    range('days',1,365)
    help('tokens',`「${esc(project.name)}」の全チャンネル、ノート、添付資料を閲覧し、本人として投稿できるキーです。同一人物のセッション名は失効後も再使用できません。`)
    return
  }
  if(a==='cfgCopy'){
    const field=$('issuedKey')
    try{await navigator.clipboard.writeText(field.value);toast('コピーしました。')}
    catch{field.focus();field.select();toast('選択されたキーを手動でコピーしてください。')}
    return
  }
  if(a==='cfgRevoke'){
    const key=find('passport',id)
    if(confirm(`@${person(key.who).name} · ${key.session} のキーを失効し、担当中のタスクを停止しますか？`)){
      await refresh('revoke',{id})
      return settings('tokens')
    }
    return
  }
  if(a==='schedules'){
    const cards=v.schedule.slice().sort((x,y)=>y.enabled-x.enabled||x.due-y.due).map(s=>
      btn('cfgSchedule',`<span class="space">${stateTag(s.enabled)} <b>@${esc(person(s.who).name)}</b>　#${esc(find('channel',s.c)?.name)}
        <span class="ellipsis" style="display:block">${esc(s.request)}</span>
        <small>${esc(s.expr)} · ${esc(s.zone)} · ${esc(s.artifact)}</small>
        <small>${s.enabled?'次回 '+dt(s.due)+'　':''}${s.last?'前回 '+dt(s.last)+' · '+esc(s.status):'未実行'}</small></span>›`,s.id,'row'))
    return modal('定期実行',`<div class="bar wrap"><b>${esc(project.name)} ${project.paused?tag('プロジェクト停止中','hot'):''}</b>${btn('cfgSchedule','＋ 新規作成','','primary')}</div>
      <small>次回・前回の表示は端末の現地時刻です。同じ予定のタスクが待機中・実行中なら、その回をスキップします。</small>
      <div class="list">${join(cards)}</div>`)
  }
  if(a==='cfgSchedule'){
    const s=id?find('schedule',id):{c,expr:'0 9 * * 1-5',zone:'Asia/Tokyo',artifact:'v1',enabled:false}
    if(!members.length&&!id)throw Error('研究員名簿で先に担当者を追加してください。')
    form(id?'定期実行を編集':'定期実行を作成','schedule',[
      ['who','担当者',mem(s.who)?s.who:'',[['','担当者を選択'],...whoOptions]],
      ['c','投稿先',s.c,v.channel.map(x=>[x.id,'# '+x.name])],
      ['request','依頼文（6000文字まで）',s.request||'','area'],
      ['artifact','対象版',s.artifact],
      ['expr','cron 式（分 時 日 月 曜日）',s.expr],
      ['zone','タイムゾーン',s.zone],
      ['enabled','定期実行を有効にする',!!s.enabled,'check']
    ],id?{id}:{},after('schedules'))
    for(const k of ['who','request','artifact','expr','zone'])input(k).required=true
    input('request').maxLength=6000
    help('schedules','例　<code>0 9 * * 1-5</code> は月曜から金曜の午前9時に実行します。担当者に設定したサービスを使用し、依頼文を指定のチャンネルに投稿します。')
    if(id)$('fields').insertAdjacentHTML('beforeend',btn('cfgUnschedule','この予定を削除',id,'warn'))
    return
  }
  if(a==='cfgUnschedule'&&confirm('この予定を削除しますか？ すでに登録されたタスクと過去の投稿は残ります。')){
    await refresh('unschedule',{id})
    return settings('schedules')
  }
}
