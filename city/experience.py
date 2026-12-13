"""完了した研究の依頼文と成果本文から、表示用の経験を抽出する。"""

import re
import unicodedata


_INPUT_LIMIT = 60_000
_OUTPUT_LIMIT = 220
_TOPIC_LIMIT = 64

_SECRET = re.compile(
    r"""
    (?:api[_\s-]?key|access[_\s-]?key|private[_\s-]?key|
       secret(?:[_\s-]?key)?|client[_\s-]?secret|
       access[_\s-]?token|refresh[_\s-]?token|auth[_\s-]?token|
       id[_\s-]?token|session[_\s-]?(?:id|key|token)|
       password|passwd|passphrase|authorization|proxy-authorization|
       set-cookie|cookie|credentials?|bearer|
       パスワード|パスフレーズ|秘密鍵|認証情報|認証トークン|
       アクセストークン|シークレット|APIキー)
    |(?:token|pwd|auth|key)["']?\s*[:=]
    |(?:https?|ftp|postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s/]+@
    |(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AIza|AKIA|ASIA)[A-Za-z0-9_-]{12,}
    |eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+
    |-----(?:BEGIN|END)\s+
    |[A-Za-z0-9+/=_-]{40,}
    """,
    re.IGNORECASE | re.VERBOSE,
)

_PEM_BEGIN = re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----", re.IGNORECASE)
_PEM_END = re.compile(r"-----END [^-]*PRIVATE KEY-----", re.IGNORECASE)
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s+|$)")
_RULE = re.compile(r"^\s*(?:={3,}|-{3,}|\*{3,}|_{3,})\s*$")
_LIST = re.compile(r"^(?:(?:[-+*•・]|\d{1,4}[.)、])\s*|\[[ xX]\]\s*)")
_LINK = re.compile(r"!?\[([^\]\n]{1,300})\]\([^)\n]*\)")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>「」]+", re.IGNORECASE)
_INLINE_CODE = re.compile(r"(`{1,3})([^`\n]{1,300})\1")
_SPACE = re.compile(r"\s+")
_SENTENCE = re.compile(r"(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z])")
_PATH = re.compile(
    r"(?<![\w./-])"
    r"(?:(?:[A-Za-z]:)?[./\\])?"
    r"(?:[A-Za-z0-9_@.-]+[/\\]){0,20}"
    r"[A-Za-z0-9_@-][A-Za-z0-9_@.-]*"
    r"\.[A-Za-z][A-Za-z0-9]{0,11}"
    r"(?![A-Za-z0-9_.-])"
)

_CODE = re.compile(
    r"""
    ^(?:
        (?:async\s+)?(?:def|class|function|interface|enum|struct|namespace|
        import|from|export|const|let|var|return|yield|raise|assert|print|
        package|using|public|private|protected|static|typedef|impl|fn|pub|
        if|elif|else|for|while|try|except|finally|with|switch|case|
        SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b
        |(?:\#include|\#define|//|/\*|\*/|>>>|\.\.\.\s|@@|\+\+\+|---\s)
        |(?:\$\s|(?:python3?|pip3?|npm|git|curl|docker|pytest)\s)
        |[A-Za-z_$][\w.$\[\]'"]*\s*(?:=(?!=)|:=|=>|\+=|-=)
        |[A-Za-z_$][\w.$]*\s*\(
        |["'][^"']{1,100}["']\s*:
        |</?[A-Za-z][^>]*>
        |[{}\[\]();,]+\s*$
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)

_LABEL = re.compile(
    r"^(?:【([^】]{1,24})】|"
    r"(結論|要点|知見|発見|原因|結果|成果|実測(?:結果)?|検証(?:結果)?|"
    r"観測(?:結果)?|確認事項|改善点|変更(?:内容|点)?|対策|解決策|"
    r"注意点|限界|制約|未確認事項|目的|依頼(?:内容)?|課題|"
    r"対象(?:ファイル|パス)?|概要|背景|方針|手法|まとめ|"
    r"Conclusion|Findings?|Results?|Summary|Purpose|Goal)"
    r"\s*[:：])\s*",
    re.IGNORECASE,
)
_FINDING = re.compile(
    r"原因|判明|確認でき|確認した|観測|実測|再現した|再現でき|"
    r"改善|短縮|削減|低減|増加|減少|向上|低下|解消|防止|回避|"
    r"失敗|成功|一致|不一致|依存|必要|有効|無効|影響|"
    r"により|によって|ために|場合は|すると|できる|できない|"
    r"分かった|わかった|示された|明らか|となった|だった|"
    r"found|observed|reduced|improved|failed|caused|requires",
    re.IGNORECASE,
)
_PURPOSE = re.compile(
    r"実装|設計|修正|改善|調査|検証|分析|比較|評価|開発|追加|"
    r"作成|構築|解決|最適化|防止|再現|抽出|要約|保存|表示|"
    r"導入|対応|整理|明らかに|調べ|実現|"
    r"implement|fix|investigate|analy[sz]e|verify|build|add",
    re.IGNORECASE,
)
_BOILERPLATE = re.compile(
    r"^(?:了解しました|承知しました|かしこまりました|お待たせしました|"
    r"以下(?:のとおり|の通り|に|が|は)|ご依頼|ご指定|ご確認ください|"
    r"以上です|よろしくお願い|ありがとうございます|"
    r"(?:作業|実装|変更|修正|対応|調査|検証)が?完了しました[。！!]?$"
    r"|(?:結論|結果|概要|まとめ|変更点|検証結果|研究報告|参考文献|出典|"
    r"再現方法|今後の課題|コード|実装例|補足|注意事項|はじめに)[。:：]?$)",
    re.VERBOSE,
)
_FORMAT_REQUEST = re.compile(
    r"コードブロック|ファイル全文|回答形式|出力形式|省略禁止|"
    r"全文だけ|説明不要|外部での実行|Git操作|着手宣言|"
    r"指示に従|回答してください|返してください|出力してください",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(
    r"未確認|未検証|未実施|未測定|未確定|推測|仮説|可能性|"
    r"とは限ら|確認できな|断定でき|不明|要検証|"
    r"not verified|untested|unconfirmed",
    re.IGNORECASE,
)
_MEASUREMENT = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|％|倍|件|回|秒|分|時間|日|文字|行|"
    r"ms|μs|ns|秒間|KB|MB|GB|MiB|GiB|fps|TPS)\b?".replace(r"\b?", ""),
    re.IGNORECASE,
)
_JAPANESE = re.compile(r"[ぁ-んァ-ヶ一-龯々]")
_CONTENT = re.compile(r"[ぁ-んァ-ヶ一-龯々A-Za-z0-9]")


def _normalize_line(line: str) -> str:
    """行の区切りを維持したまま、不可視の制御文字を除く。"""
    return "".join(
        " " if char == "\t" else char
        for char in line
        if char == "\t" or unicodedata.category(char) not in {"Cc", "Cf", "Cs"}
    )


def _sensitive(line: str) -> bool:
    normalized = unicodedata.normalize("NFKC", line)
    return bool(_SECRET.search(normalized))


def _inline_text(match: re.Match) -> str:
    value = match.group(2).strip()
    if len(value) > 80 or _CODE.match(value):
        return " "
    if any(char in value for char in "{};\n"):
        return " "
    return value


def _clean(text: str) -> str:
    text = _LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _INLINE_CODE.sub(_inline_text, text)
    text = text.replace("**", "").replace("__", "").replace("~~", "")
    text = text.replace("`", "")
    text = _SPACE.sub(" ", text).strip()
    return text.strip(" \t|")


def _prose(text: str, *, request: bool = False):
    """コード領域と機密行を除き、本文と直前の見出し情報を返す。"""
    fence = ""
    in_key = False
    section = ""
    lines = (text or "")[:_INPUT_LIMIT].splitlines()

    for index, raw in enumerate(lines):
        line = _normalize_line(raw)
        normalized = unicodedata.normalize("NFKC", line)

        if _PEM_BEGIN.search(normalized):
            in_key = True
        if in_key:
            if _PEM_END.search(normalized):
                in_key = False
            continue

        marker = _FENCE.match(line)
        if fence:
            stripped = line.strip()
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = ""
            continue
        if marker:
            fence = marker.group(1)
            continue

        if not line.strip() or _sensitive(line):
            continue
        if line.startswith("    ") and not _JAPANESE.search(line):
            continue

        line = line.strip()
        if _RULE.fullmatch(line) or line.startswith((">", "|", "<!--")):
            continue

        heading = _HEADING.match(line)
        setext = index + 1 < len(lines) and bool(
            re.fullmatch(r"\s*(?:={3,}|-{3,})\s*", lines[index + 1])
        )
        if heading or setext:
            section = _clean(_HEADING.sub("", line).strip("# "))[:48]
            if not request:
                continue
            line = section

        line = _LIST.sub("", line).strip()
        if not line or _CODE.match(line):
            continue

        line = _clean(line)
        label = _LABEL.match(line)
        if label:
            section = label.group(1) or label.group(2) or ""
            line = line[label.end() :].strip()
        if not line or _sensitive(line) or _CODE.match(line):
            continue
        if line.count("|") >= 2 or line.count(";") >= 2:
            continue
        if not _CONTENT.search(line):
            continue

        for sentence in _SENTENCE.split(line):
            sentence = sentence.strip()
            if not sentence or _BOILERPLATE.search(sentence):
                continue
            if _CODE.match(sentence) or not _CONTENT.search(sentence):
                continue
            yield sentence, section


def _clip(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit == 1:
        return "…"

    prefix = text[: limit - 1]
    boundary = max(prefix.rfind(mark) for mark in ("。", "、", "；", " ", "，"))
    if boundary >= limit * 0.7:
        prefix = prefix[: boundary + 1]
    return prefix.rstrip(" 、，；。") + "…"


def _topic(request: str) -> str:
    best = ""
    best_score = -1
    path = ""

    for index, (sentence, section) in enumerate(_prose(request, request=True)):
        if not path:
            match = _PATH.search(sentence)
            if match:
                path = match.group(0)

        if _FORMAT_REQUEST.search(sentence):
            continue

        score = 0
        if _PURPOSE.search(sentence):
            score += 6
        if re.search(r"目的|依頼|課題|概要|Goal|Purpose", section, re.IGNORECASE):
            score += 5
        if _JAPANESE.search(sentence):
            score += 2
        if 8 <= len(sentence) <= 100:
            score += 2
        if index < 3:
            score += 2
        if _PATH.fullmatch(sentence):
            score -= 5
        if score > best_score:
            best = sentence
            best_score = score

    best = re.sub(
        r"(?:してください|して下さい|をお願いします|をお願い(?:します)?|"
        r"してほしい|して欲しい|ください|下さい)[。！!]*$",
        "",
        best,
    ).strip(" 。！!")

    if path:
        if path in best:
            best = best.replace(path, "", 1).strip(" 　「」『』()（）:：、")
            best = re.sub(r"^(?:の|を|に|で|について)\s*", "", best)
        path = _clip(path, 44 if best else _TOPIC_LIMIT)
        if best:
            return path + "：" + _clip(best, _TOPIC_LIMIT - len(path) - 1)
        return path

    return _clip(best, _TOPIC_LIMIT)


def _findings(result: str):
    candidates = []
    seen = set()

    for index, (sentence, section) in enumerate(_prose(result)):
        key = re.sub(r"[\s。、，.!！?？]", "", sentence).casefold()
        if len(key) < 4 or key in seen:
            continue
        seen.add(key)

        score = 0
        if re.search(
            r"結論|知見|発見|原因|実測|検証結果|観測|結果|"
            r"Conclusion|Findings?|Results?",
            section,
            re.IGNORECASE,
        ):
            score += 6
        if _FINDING.search(sentence):
            score += 5
        if _MEASUREMENT.search(sentence):
            score += 4
        if _JAPANESE.search(sentence):
            score += 2
        if 12 <= len(sentence) <= 140:
            score += 3
        if index < 3:
            score += 1
        if _UNCERTAIN.search(sentence):
            score += 1
        if _FORMAT_REQUEST.search(sentence):
            score -= 8
        if re.search(r"参考文献|出典|目次|再現手順", section):
            score -= 5
        if sentence.endswith(("ください。", "ください", "します。", "予定です。")):
            score -= 3
        if len(sentence) > 300:
            score -= 4

        candidates.append((score, index, sentence))

    candidates.sort(key=lambda item: (-item[0], item[1]))
    return candidates


def summarize(request: str, result: str) -> str:
    """依頼の話題と成果に記載された知見を、合計220文字以内で返す。

    外部状態を参照せず、入力にない検証結果や成功の事実を補わない。
    本文を抽出できない場合は、依頼の対象と目的を優先する。
    """
    topic = _topic(request)
    findings = _findings(result)

    if not findings:
        return "話題：" + topic if topic else ""

    first = findings[0][2]
    if not topic:
        return "知見：" + _clip(first, _OUTPUT_LIMIT - len("知見："))

    prefix = "話題：" + topic + "｜知見："
    budget = _OUTPUT_LIMIT - len(prefix)
    detail = _clip(first, budget)

    if len(first) < budget:
        for score, _, sentence in findings[1:]:
            if score < 3:
                break
            if sentence in first or first in sentence:
                continue
            separator = "" if first.endswith(("。", "！", "？", "!", "?")) else "。"
            remaining = budget - len(detail) - len(separator)
            if len(sentence) <= remaining:
                detail += separator + sentence
                break

    return prefix + detail
