async function openExplorer(notesOnly = false) {
  const project = p;
  const owner = v.me.owner;
  const pageSize = 40;
  const kinds = {
    message: '投稿',
    note: 'ノート',
    job: 'タスク',
    judgment: '判断',
    approval: '承認',
    asset: '資料',
    commit: 'コミット'
  };

  modal(notesOnly ? 'ノート検索' : '横断検索', `
    <form id="explorerForm" role="search">
      <div class="fields">
        <div class="row wrap">
          <input id="explorerQuery" class="flex" type="search"
            aria-label="検索語" placeholder="検索語（空白区切りでAND検索）"
            autocomplete="off" style="min-width:0">
          <button type="submit" class="primary">検索</button>
        </div>
        <div class="row wrap">
          <label>種別
            <select id="explorerKind">
              <option value="">すべての種別</option>
              ${Object.entries(kinds).map(([kind, label]) => `
                <option value="${kind}"${notesOnly && kind === 'note' ? ' selected' : ''}>
                  ${label}
                </option>
              `).join('')}
            </select>
          </label>
          ${owner ? `
            <label>検索範囲
              <select id="explorerScope">
                <option value="current">現案件</option>
                <option value="all">全案件</option>
              </select>
            </label>
          ` : '<span class="tag">現案件</span>'}
          <label class="row">
            <input id="explorerLatest" type="checkbox"${notesOnly ? ' checked' : ''}>
            ノートは最新版のみ
          </label>
        </div>
        <details>
          <summary>詳細条件</summary>
          <div class="row wrap">
            <label class="flex" style="min-width:0">作者ID
              <input id="explorerWho" type="text" placeholder="指定なし"
                autocomplete="off" style="width:100%;box-sizing:border-box">
            </label>
            <label class="flex" style="min-width:0">チャンネルID
              <input id="explorerChannel" type="text" placeholder="指定なし"
                autocomplete="off" style="width:100%;box-sizing:border-box">
            </label>
          </div>
        </details>
      </div>
    </form>
    <div class="bar row wrap">
      <span id="explorerStatus" class="flex" role="status" aria-live="polite"></span>
    </div>
    <div id="explorerResults" aria-label="検索結果"></div>
    <nav id="explorerPager" class="row wrap" aria-label="検索結果のページ送り" hidden>
      <button id="explorerPrev" type="button" class="flex">前の40件</button>
      <span id="explorerPage"></span>
      <button id="explorerNext" type="button" class="flex">次の40件</button>
    </nav>
  `);

  const form = $('explorerForm');
  const query = $('explorerQuery');
  const kind = $('explorerKind');
  const scope = owner ? $('explorerScope') : null;
  const latest = $('explorerLatest');
  const who = $('explorerWho');
  const channel = $('explorerChannel');
  const status = $('explorerStatus');
  const results = $('explorerResults');
  const pager = $('explorerPager');
  const prev = $('explorerPrev');
  const next = $('explorerNext');
  const page = $('explorerPage');

  const dateFormat = new Intl.DateTimeFormat('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  });

  let filters = null;
  let offset = 0;
  let more = false;
  let requestId = 0;

  function readFilters() {
    const data = {
      p: project,
      q: query.value.trim(),
      all: owner && scope.value === 'all',
      kind: kind.value,
      latest: latest.checked
    };
    const authorId = who.value.trim();
    const channelId = channel.value.trim();
    if (authorId) data.who = authorId;
    if (channelId) data.c = channelId;
    return data;
  }

  function renderResult(item) {
    const [, type, , version] = item.ref.split('/');
    const label = Object.prototype.hasOwnProperty.call(kinds, type)
      ? kinds[type]
      : type;
    const created = new Date(Number(item.created) * 1000);
    const date = Number.isNaN(created.getTime()) ? '' : dateFormat.format(created);
    const button = document.createElement('button');

    button.type = 'button';
    button.className = 'card';
    button.style.cssText = [
      'display:block',
      'width:100%',
      'max-width:100%',
      'box-sizing:border-box',
      'text-align:left',
      'white-space:normal',
      'overflow-wrap:anywhere',
      'cursor:pointer',
      'font:inherit',
      'color:inherit',
      'margin-bottom:8px'
    ].join(';');

    button.innerHTML = `
      <span class="row wrap">
        <span class="tag">${esc(label || 'その他')}</span>
        ${type === 'note' && version
          ? `<span class="tag">第${esc(version)}版</span>`
          : ''}
        ${item.archived ? '<span class="tag">アーカイブ済み</span>' : ''}
        <strong class="link flex" style="min-width:0">
          ${esc(item.title || '（無題）')}
        </strong>
      </span>
      <small class="row wrap">
        ${date ? `<time datetime="${created.toISOString()}">${esc(date)}</time>` : ''}
        <span>${esc(item.author || '作者不明')}</span>
        <span>${esc(item.project || '案件名なし')}</span>
        ${item.channel ? `<span>#${esc(item.channel)}</span>` : ''}
      </small>
      ${item.snippet ? `
        <span style="display:block;white-space:pre-wrap;margin-top:6px">${esc(item.snippet)}</span>
      ` : ''}
    `;

    button.onclick = () => openEvidence(item.ref);
    return button;
  }

  function updatePager() {
    pager.hidden = offset === 0 && !more;
    pager.style.display = pager.hidden ? 'none' : '';
    prev.disabled = offset === 0;
    next.disabled = !more;
    page.textContent = `${Math.floor(offset / pageSize) + 1}ページ`;
  }

  async function search(data, targetOffset) {
    const id = ++requestId;
    status.textContent = '検索中…';
    results.setAttribute('aria-busy', 'true');
    prev.disabled = true;
    next.disabled = true;

    try {
      const response = await api('search', {
        ...data,
        offset: targetOffset
      });

      if (id !== requestId || !form.isConnected) return;

      if (!response || !Array.isArray(response.results)) {
        throw new Error('検索結果を取得できませんでした。');
      }

      const items = response.results;
      const fragment = document.createDocumentFragment();

      for (const item of items) {
        fragment.appendChild(renderResult(item));
      }

      filters = data;
      offset = targetOffset;
      more = Boolean(response.more);
      results.replaceChildren(fragment);

      status.textContent = items.length
        ? `${offset + 1}〜${offset + items.length}件を表示${more ? '（続きあり）' : ''}`
        : '該当する結果はありません。';

      if (targetOffset > 0 || document.activeElement === prev ||
          document.activeElement === next) {
        status.scrollIntoView({ block: 'start' });
      }
    } catch (error) {
      if (id !== requestId || !form.isConnected) return;
      status.textContent = '検索に失敗しました。もう一度お試しください。';
    } finally {
      if (id === requestId && form.isConnected) {
        results.removeAttribute('aria-busy');
        updatePager();
      }
    }
  }

  form.onsubmit = event => {
    event.preventDefault();
    search(readFilters(), 0);
  };

  prev.onclick = () => {
    if (filters && offset > 0) {
      search(filters, Math.max(0, offset - pageSize));
    }
  };

  next.onclick = () => {
    if (filters && more) {
      search(filters, offset + pageSize);
    }
  };

  updatePager();
  await search(readFilters(), 0);
}
