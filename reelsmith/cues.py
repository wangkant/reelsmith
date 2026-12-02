"""The one table of narration cues: words that say a picture carries a thought, a rumour, a surprise, a doubt, a
number and the like, and the device that shows each (a mark the tool can draw by itself, a card, or a bubble or stamp
only the screenplay can fill)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_NUM = r"[0-9零一二两三四五六七八九十百千万亿几]"
# Han number words with a unit; "几" only after a measure word ("好几年", "几十年"), never alone ("几个人")
# never an ordinal or a phrase ("第一次", "有一天", "这一年") nor a bare "一" with a unit ("一天", "一次")
NUMBER = re.compile(r"(?<!第)(?!(?<=[有某这那哪每])一)(?!一个?(?:年|天|次|个月|小时|分钟|倍)(?![0-9零一二两三四五六七八九十百千万]))"
                    r"(?:好|二?十|几十|几百|几千|上|近|整整)?" + _NUM + r"*" + r"[0-9零一二两三四五六七八九十百千万亿]"
                    r"多?(?:个)?(?:年|岁|米|吨|天|个月|万|元|斤|公里|倍|世纪|%|小时|分钟|次)(?:多(?=[，。,.]|$))?|"
                    r"好几(?:年|天|个月|次|十年)|"
                    r"几十(?:年|万|次)|\b\d[\d,.]*\s*(?:years?|days?|months?|hours?|times|%|percent|tons?|metres?|"
                    r"meters?|feet|dollars?|pounds?|francs?|lire)?\b")


@dataclass(frozen=True)
class Cue:
    kind: str                   # the storyboard's name for it
    pattern: str
    device: str                 # "mark:<kind>", "card", "bubble" or "stamp"


# strongest first; a determined beat is matched before a surprise, so "偏偏要" never reads as shock
TABLE: tuple[Cue, ...] = (
    Cue("a number", NUMBER.pattern, "card"),
    Cue("determination", r"偏偏(?=要|不|就|把|拿)|(?<!偏)偏要|非要|硬要|硬是|一心|决心|下定|发誓|坚持|铁了心|咬牙|"
                         r"认准|认定|不肯罢休|动了手|动手干|开工|开干|"
                         r"\b(?:insists?|determined|vows?|swears?|refuses? to give up|stubborn(?:ly)?)\b",
        "mark:resolve"),
    Cue("a refusal", r"其实不是|并不是|根本不是|退货|退回|拒绝|不要了|没人要|判(?:了|成|为)?废|废(?:石|料)|不行|驳回|否决|不准|"
                     r"\b(?:refused?|rejected?|turned (?:it|him|her|them) down|banned|forbade)\b", "stamp"),
    Cue("a rumour", r"听说|据说|都说|传说|流传|传得|消息|有人说|说法|\b(?:rumou?rs?|news|they said|people said|"
                    r"word spread)\b", "bubble"),
    Cue("a thought", r"想|觉得|以为|心里|梦|打算|琢磨|盘算|\b(?:think|thinks|thought|believes?|wonders?|imagines?|"
                     r"dreams?|hopes?|plans?)\b", "bubble"),
    Cue("anger", r"气得|生气|愤怒|大怒|恼|骂|火冒|抢走|不服|\b(?:angry|furious|rage|outraged?|stole)\b", "mark:anger"),
    Cue("a surprise", r"竟|居然|没想到|偏偏|突然|结果|原来|谁知|反倒|反而|本来|却|等来的|！|!|\b(?:suddenly|instead|turned out|"
                      r"but then|surprise)", "mark:shock"),
    Cue("a doubt", r"吗|难道|怎么|为什么|哪儿|哪里|摆哪|谁|疑|不信|没结果|摇头|商量|？|\?|\b(?:why|how|whether|"
                   r"doubts?|nobody knew)\b", "mark:question"),
    Cue("strain", r"(?<![哪恐])怕|吓|慌|难运|太难|费劲|吃力|(?<![积连劳])累(?!积)|熬|拼命|紧张|担心|毛病|又贵|一凿就是|扛着|搬不动|拖着|"
                  r"\b(?:afraid|scared|feared?|worried|struggles?|exhausted|heavy)\b", "mark:sweat"),
    Cue("success", r"终于|(?<![变当])成了|出名|有名|了不起|惊艳|排队|全世界|夸|成功|轰动|\b(?:finally|famous|success|"
                   r"admired?|marvel(?:led)?|triumph)\b", "mark:sparkles"),
)
KINDS = {c.kind: c for c in TABLE}
# what a picture's own "does" shows of a feeling, in the screenplay's plain English: the mark of that face, for a
# picture whose narration has no cue of its own
DOES: tuple[Cue, ...] = (
    Cue("strain", r"\b(?:breathing hard|panting|puffing|out of breath|wip(?:es|ing) (?:his|her|their) (?:brow|forehead|"
                  r"face)|mops? (?:his|her|their) brow|stagger(?:s|ing)|heav(?:es|ing)|straining|struggl(?:es|ing))\b",
        "mark:sweat"),
    Cue("determination", r"\b(?:jaw set|sets? (?:his|her|their) jaw|rolls? up (?:his|her|their) sleeves|squares? "
                         r"(?:his|her|their) shoulders|plants? (?:his|her|their) feet|fists? clenched|"
                         r"clench(?:es|ing) (?:both|his|her|their) fists)\b", "mark:resolve"),
    Cue("a doubt", r"\b(?:scratch(?:es|ing) (?:his|her|their) (?:head|beard|chin)|shrugs?|shrugging|puzzled|"
                   r"frown(?:s|ing) at)\b", "mark:question"),
    Cue("a surprise", r"\b(?:gasps?|gasping|jaw drops|eyes wide|jumps back|recoils?|stumbles back)\b", "mark:shock"),
    Cue("anger", r"\b(?:shakes? (?:his|her|their) fists?|stamps? (?:his|her|their) foot|glares?|glaring|red-faced)\b",
        "mark:anger"),
    Cue("success", r"\b(?:beams?|beaming|cheers?|cheering|clap(?:s|ping)? (?:and|(?:his|her|their) hands)|"
                   r"grins? proudly|proudly)\b", "mark:sparkles"),
    Cue("an idea", r"\b(?:snaps? (?:his|her|their) fingers|taps? (?:his|her|their) temple|(?:face|eyes) lights? up)\b",
        "mark:idea"),
)
# the marks that answer each kind, when a screenplay already gives a mark there
FITS = {"a surprise": {"shock", "exclaim", "sweat", "dizzy", "anger", "tears"},
        "a doubt": {"question", "sweat", "dizzy", "gloom"},
        "determination": {"resolve", "anger", "sweat", "sparkles", "exclaim"},
        "anger": {"anger", "steam", "shock", "exclaim"},
        "strain": {"sweat", "shock", "dizzy", "gloom", "tears"},
        "success": {"sparkles", "star", "hearts", "exclaim", "idea"}}
# what the tool may add by itself: a mark of the kind or the number on a card (a rumour states no doubt, so it gets
# no question mark of its own)
OWN = ("mark", "card")
AUTO: dict[str, str] = {}
# a bare exclamation or "结果" only says something follows: any other cue in the same words says what
WEAK = re.compile(r"^(?:！|!|结果)$")


@dataclass
class Found:
    kind: str
    device: str
    word: str
    at: int                     # where the word starts in the text searched


def find(text: str, kinds: tuple[str, ...] | None = None) -> Found | None:
    """The strongest cue in a text, or None."""
    weak = None
    for c in TABLE:
        if kinds is not None and c.kind not in kinds:
            continue
        m = re.search(c.pattern, text, re.I)
        if m and m.group(0).strip():
            got = Found(c.kind, c.device, m.group(0).strip(), m.start())
            if weak is None and c.kind == "a surprise" and WEAK.match(got.word):
                weak = got
                continue
            return got
    return weak


def find_all(text: str, kinds: tuple[str, ...] | None = None) -> list[Found]:
    """Every kind's cue in a text, strongest first (a bare exclamation last)."""
    out, weak = [], []
    for c in TABLE:
        if kinds is not None and c.kind not in kinds:
            continue
        m = re.search(c.pattern, text, re.I)
        if m and m.group(0).strip():
            got = Found(c.kind, c.device, m.group(0).strip(), m.start())
            (weak if c.kind == "a surprise" and WEAK.match(got.word) else out).append(got)
    return out + weak


def in_does(text: str) -> Found | None:
    """The mark a picture's "does" shows by itself (a sweat on "breathing hard", a question on a shrug), or None."""
    for c in DOES:
        m = re.search(c.pattern, text or "", re.I)
        if m:
            return Found(c.kind, c.device, m.group(0), m.start())
    return None


def own(kind: str) -> str | None:
    """The device the tool adds by itself for a kind: "mark:<kind>" or "card", or None when only the screenplay can
    fill it."""
    dev = AUTO.get(kind) or KINDS[kind].device
    return dev if dev.split(":")[0] in OWN else None


def card_text(word: str) -> str | None:
    """A number cue as a card: at most 6 characters or 3 words."""
    word = word.strip()
    if re.search(r"[㐀-鿿]", word):
        return word if len(word) <= 6 else None
    return word if len(word.split()) <= 3 else None
