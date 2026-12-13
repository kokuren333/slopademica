from pathlib import Path
import json
from .labs import LABS, COLORS


def portrait(i):
    sheet, tile = divmod(i, 25)
    row, col = divmod(tile, 5)
    edges = (
        [0, 265, 534, 790, 1036, 1254] if sheet == 4 else [0, 251, 502, 753, 1004, 1254]
    )
    size = min(250, edges[row + 1] - edges[row]) - 10
    x = (col + 0.5) * 1254 / 5 - size / 2
    y = (edges[row + 1] + edges[row] - size) / 2
    return {
        "sheet": f"{sheet + 1:02d}",
        "style": f"background-size:{125400 / size:.3f}%;background-position:{100 * x / (1254 - size):.3f}% {100 * y / (1254 - size):.3f}%",
    }


def profiles():
    detail = Path(__file__).with_name("people.tsv")
    lines = (
        detail.read_text(encoding="utf8").strip().splitlines()
        if detail.exists()
        else []
    )
    stories = {
        k: v
        for k, *v in (
            r.split("|")
            for r in Path(__file__)
            .with_name("stories.tsv")
            .read_text(encoding="utf8")
            .splitlines()
        )
    }
    roster = []
    for i, (lab, names, roles, goal) in enumerate(LABS):
        for j, (name, role) in enumerate(
            zip(names.split(), roles.split(), strict=True)
        ):
            full, age, base, bio, lens = (
                lines[len(roster)].split("|") if lines else (name, "", "", "", goal)
            )
            story, habit, voice = stories.get(
                f"lab{i + 1:02d}-{j + 1:02d}", ("", "", "")
            )
            roster.append(
                dict(
                    portrait=portrait(len(roster)),
                    story=story,
                    habit=habit,
                    voice=voice,
                    id=f"lab{i + 1:02d}-{j + 1:02d}",
                    lab=lab,
                    name=name,
                    role=role,
                    goal=goal,
                    full=full,
                    age=age,
                    base=base,
                    bio=bio,
                    lens=lens,
                    color=COLORS[i],
                )
            )
    return roster


if __name__ == "__main__":
    html = """<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Slopademica · 研究員名簿</title>
<style>body{margin:0 auto;background:#f6f6f1;color:#152f30;max-width:1250px;padding:32px 5%;font:15px/1.7 system-ui}header{display:flex;align-items:center;gap:12px}b{font-size:20px}i{background:#165b53;color:#fff;font-size:22px;padding:4px 14px;border-radius:14px}h1{font-size:clamp(24px,4vw,40px);margin-bottom:0}p{margin:6px 0 15px}section{align-items:start;display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(min(325px,100%),1fr))}article{border:1px solid #dddeda;border-radius:16px;padding:19px;background:white}small{color:#607272}aside{display:flex;gap:10px;flex-wrap:wrap;padding:16px 0;position:sticky;top:0;background:#f6f6f1}input,select{border:1px solid #bbccca;border-radius:10px;padding:11px;font:inherit;max-width:100%}input{flex:1}strong{font-size:14px}footer{color:#28534e;background:#f3f7f5;padding:10px;border-radius:8px}summary{cursor:pointer;color:#17615a;padding:10px 0;font-weight:bold}details{font-size:14px}.portrait{display:block;width:68px;height:68px;flex:none;border-radius:20px}article header{margin-bottom:10px}</style>
<header><i>S</i><b>Slopademica</b> / 研究員名簿</header><h1>15研究室の研究員を探す</h1><small>全員が架空のプロフィールです。呼び名でメンションできます。</small>
<aside><input id="q" placeholder="名前・専門・キーワード"><select id="l"><option value="">全研究室</option></select><b id="n"></b></aside><section id="list"></section>
<script>const people=DATA;for(let lab of new Set(people.map(x=>x.lab)))l.add(new Option(lab,lab));function draw(){let a=people.filter(x=>(!l.value||x.lab==l.value)&&JSON.stringify(x).toLowerCase().includes(q.value.toLowerCase()));n.textContent=a.length+'人';list.innerHTML=a.map(x=>`<article><small>${x.lab} · ${x.id}</small><header><span class="portrait" style="background-color:${x.color};background-image:url(city/static/avatars/${x.portrait.sheet}.webp);${x.portrait.style}"></span><b style="color:${x.color}">@${x.name}</b><strong>${x.role}</strong></header>${x.bio?'<p>'+x.full+' · '+x.age+'歳 · '+x.base+'</p><p>'+x.bio+'</p>':''}<footer>${x.lens}</footer><details><summary>プロフィール詳細</summary><h3>転機</h3><p>'+x.story+'</p><h3>判断の癖と考えを変える条件</h3><p>'+x.habit+'</p><blockquote>「'+x.voice+'」</blockquote><p><strong>'+x.lab+'</strong>　'+x.goal+'</p><p>同じ研究室　'+people.filter(y=>y.lab===x.lab&&y.id!==x.id).map(y=>'@'+y.name+'（'+y.role+'）').join('、')+'</p></details></article>`).join('')}q.oninput=l.onchange=draw;draw()</script></html>"""
    Path("roster.html").write_text(
        html.replace("DATA", json.dumps(profiles(), ensure_ascii=False)),
        encoding="utf8",
    )
