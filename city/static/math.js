// Preserve delimiters, escaped dollars and TeX syntax through Markdown parsing.
marked.use({extensions:[{
 name:'formula',level:'inline',
 start(s){return s.search(/[$]|\\[$([]/)},
 tokenizer(s){
  const m=/^(?:\\\$|\$\$[\s\S]+?\$\$|\$(?!\s)(?:\\.|[^$\n\\])+?\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/.exec(s)
  if(m)return {type:'formula',raw:m[0]}
 },
 renderer(t){return esc(t.raw)}
}]})
function renderMathSafe(node) {
  if (!(node instanceof Element) || typeof renderMathInElement !== "function") return;

  const skip = "code, pre, script, style, textarea, title, noscript, template, select, option, svg, math, .katex, .katex-display, .katex-error";
  if (node.closest(skip)) return;

  const doc = node.ownerDocument;

  function renderText(text) {
    const source = text.data.replace(/\\\(([\s\S]+?)\\\)/g,(_,s)=>'$'+s+'$').replace(/\\\[([\s\S]+?)\\\]/g,(_,s)=>'$$'+s+'$$');
    if (!source.includes("$")) return;

    const fragment = doc.createDocumentFragment();
    let start = -1;
    let delimiter = "";
    let offset = 0;

    // Markdown処理で失われたエスケープは復元できない。DOMに残るものだけを判定する。
    for (const match of source.matchAll(/\\[\\$]|\${2,}|\$/g)) {
      const token = match[0];
      const index = match.index;
      if (token.startsWith("\\")) continue;

      if (token.length > 2) {
        start = -1;
        continue;
      }

      if (start !== -1 && token === delimiter) {
        const body = source.slice(start + token.length, index);
        const end = index + token.length;

        // 金額との区別が曖昧な場合や、改行をまたぐインライン式は本文を優先する。
        const ambiguous = token === "$" && (
          /\s$|[\r\n]/.test(body) ||
          /\d/.test(source[end] || "") ||
          /^\d[\d,.]*(?:$|\s+[A-Za-z])/.test(body)
        );

        if (body.trim() && !ambiguous) {
          const span = doc.createElement("span");
          span.textContent = source.slice(start, end);

          try {
            renderMathInElement(span, {
              delimiters: [{ left: token, right: token, display: token === "$$" }],
              trust: false,
              throwOnError: false,
              maxExpand: 500,
              maxSize: 10,
              macros: {}
            });

            if (span.querySelector(".katex, .katex-error")) {
              fragment.append(source.slice(offset, start), span);
              offset = end;
            }
          } catch {
            // 失敗した式は元の文字列を残し、後続の式を処理する。
          }

          start = -1;
          continue;
        }
      }

      start = -1;
      if (token === "$" && (!source[index + 1] || /\s/.test(source[index + 1]))) continue;

      start = index;
      delimiter = token;
    }

    if (offset || source.includes("\\$")) {
      fragment.append(source.slice(offset));
      for(const n of fragment.childNodes)if(n.nodeType===3)n.data=n.data.replaceAll("\\$","$");
      text.replaceWith(fragment);
    }
  }

  // 要素境界をまたぐ式は結合せず、既存のDOMとイベントを維持する。
  const walker = doc.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  let text = walker.nextNode();
  while (text) {
    const next = walker.nextNode();
    if (text.parentElement && !text.parentElement.closest(skip)) renderText(text);
    text = next;
  }
}
