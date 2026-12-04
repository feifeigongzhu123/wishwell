# -*- coding: utf-8 -*-
"""WishWell 内容安全模块。

三层策略：
1. 硬性拦截：侮辱、色情、暴力威胁、歧视、非法组织等明确违规内容；
2. 标记审查：自伤、联系方式、网址、身份证、金钱、违法话题等高风险内容，
   先允许发布，但写入 flagged，后台人工复核、可删除；
3. 归一化：全半角、大小写、零宽字符、形近字、火星文、拆字、重复字，
   尽量把绕过写法还原后再匹配。

注意：这是规则过滤，不是语义审核。真正的兜底是后台人工审查。
"""
from __future__ import annotations

import re
import unicodedata

# 硬性拦截词。尽量使用较长、语义明确的词组，减少“妈妈的”这类误伤。
BLOCK_TERMS = [
    # 侮辱 / 攻击
    "傻逼", "傻b", "煞笔", "沙比", "傻批", "傻币", "沙壁", "杀笔", "二逼", "装逼",
    "逼样", "白痴", "弱智", "脑残", "智障", "低能儿", "蠢货", "蠢猪", "猪脑",
    "混蛋", "王八蛋", "狗东西", "狗娘养", "贱人", "贱货", "婊子", "骚货", "骚逼",
    "淫妇", "荡妇", "人渣", "渣男", "狗日的", "妈的智障",
    # 性 / 色情
    "操你", "操你妈", "操你祖宗", "草泥马", "草你妈", "日你妈", "日你仙人",
    "干你妈", "干你娘", "你妈的", "他妈的", "妈的逼", "妈了个逼",
    "鸡巴", "鸡吧", "阴茎", "阴道", "性交", "做爱", "口交", "肛交", "射精",
    "约炮", "援交", "卖淫", "嫖娼", "妓女", "强奸", "轮奸", "迷奸", "裸照",
    "色情", "淫秽", "黄片", "黄色网站",
    # 暴力 / 恐怖
    "去死吧", "死全家", "杀你全家", "杀了你", "砍死你", "弄死你", "打死你",
    "炸弹", "炸药", "恐怖袭击", "枪支",
    # 非法组织 / 歧视
    "法轮功", "支那", "东亚病夫", "汉奸", "黑鬼", "白皮猪",
    # 英文
    "fuck", "fucking", "fucker", "shit", "bitch", "asshole", "bastard",
    "dick", "cock", "pussy", "cunt", "whore", "slut", "porn", "rape",
    "nigger", "faggot", "retard", "bomb", "sex",
    # 拼音 / 缩写（长词，可做包含匹配）
    "nmsl", "wcnm", "cnmb", "wdnmd", "qnmd", "nmb", "mmp", "rnm", "jbm",
    "caonima", "caonm", "gouniangyang", "shabi",
]

# 短缩写只在英文/拼音边界匹配，避免 internet / pizza 之类误伤。
LATIN_TERMS = [
    "fuck", "fucking", "fucker", "shit", "bitch", "asshole", "bastard",
    "dick", "cock", "pussy", "cunt", "whore", "slut", "porn", "rape",
    "nigger", "faggot", "retard", "bomb", "sex",
    "sb", "zz", "nt", "tmd", "nmsl", "cnm", "wcnm", "cnmb", "wdnmd",
    "qnmd", "nmb", "mmp", "rnm", "jbm", "caonima", "caonm",
]
LATIN_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(sorted(map(re.escape, LATIN_TERMS), key=len, reverse=True)) + r")(?![a-z])"
)

# 形近字母（西里尔 / 希腊 / 特殊拉丁）统一成英文。
HOMOGLYPHS = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "к": "k", "м": "m", "т": "t", "в": "b", "н": "h", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "ɡ": "g", "ӏ": "l", "ı": "i",
    "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p",
    "τ": "t", "υ": "u", "χ": "x",
})

# 火星文 / 数字替代。
LEET = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
    "8": "b", "9": "g", "@": "a", "$": "s", "!": "i", "|": "l", "€": "e",
})

# 标记审查（不拦截，交后台人工复核）
FLAG_RULES = [
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "疑似手机号"),
    (re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "疑似身份证号"),
    (re.compile(r"(?i)(?:https?://|www\.)"), "疑似网址"),
    (re.compile(r"(?i)(?:\bqq\b|微信|weixin|wechat|\bwx\b|加我|私聊|联系我|扫码)"), "疑似联系方式"),
    (re.compile(r"(?:自杀|不想活|活不下去|结束生命|自残|割腕|跳楼|烧炭|安眠药)"), "疑似自我伤害"),
    (re.compile(r"(?:毒品|吸毒|贩毒|冰毒|大麻|赌博|赌场|传销|诈骗|洗钱)"), "疑似违法话题"),
    (re.compile(r"(?:转账|汇款|借钱|付款|红包|刷单|返利)"), "疑似金钱信息"),
]


def normalize(text: str) -> str:
    """把常见绕过写法还原成可匹配的紧凑小写串。"""
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    t = t.translate(HOMOGLYPHS)
    # 去掉变音符号：fück -> fuck
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    # 零宽、方向控制等不可见字符
    t = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]", "", t)
    t = t.translate(LEET)
    # 去掉空白、标点、符号、下划线，只留文字和数字
    t = re.sub(r"[\W_]+", "", t, flags=re.UNICODE)
    # 重复字压缩：傻傻逼逼 -> 傻逼
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


_BLOCK_NORM = []
for _term in BLOCK_TERMS:
    _n = normalize(_term)
    if _n and _n not in _BLOCK_NORM:
        _BLOCK_NORM.append(_n)


def inspect(text: str) -> dict:
    """返回 {blocked, reason, flag}。

    blocked=True 时拒绝发布；blocked=False 且 flag 非空时允许发布但标记待审。
    """
    raw = str(text or "")
    norm = normalize(raw)

    for term in _BLOCK_NORM:
        if term in norm:
            return {"blocked": True, "reason": "包含不和谐词汇", "flag": None}

    if LATIN_RE.search(norm):
        return {"blocked": True, "reason": "包含不和谐词汇", "flag": None}

    flags = []
    for pattern, reason in FLAG_RULES:
        if pattern.search(raw) and reason not in flags:
            flags.append(reason)
    return {"blocked": False, "reason": None, "flag": "、".join(flags) if flags else None}


if __name__ == "__main__":
    samples = [
        "逢考必过，下笔如有神",
        "傻 逼",
        "傻*逼",
        "傻傻逼逼",
        "S B",
        "Fu~ck",
        "n m s l",
        "今日你们辛苦了",
        "希望妈妈的身体健康",
        "妈妈的愿望",
        "希望世界上不再有杀人",
        "希望远离毒品",
        "我的电话 13800138000",
        "我不想活了",
        "Internet 真好",
        "pizza",
        "本周六下午三点见",
    ]
    for s in samples:
        print(s, "=>", inspect(s))
