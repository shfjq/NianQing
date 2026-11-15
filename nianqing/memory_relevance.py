"""Small lexical admission rules for fusion, never a ranker or fact authority.

Query wrappers are weak evidence, not a global substring blacklist. Compound
topics, literal names and existing short slots survive; alternatives stay OR.
All objects are request-local so private queries do not enter a global cache.
"""

import json
import re
from dataclasses import dataclass
from typing import Literal

import jieba

STOP_WORDS = frozenset(
    "我 你 他 她 它 的 了 呢 吗 啊 是 有 还 在 那 这 条 个 本书 请 再 说 再说 一遍 喜欢 现在 目前 已经 之前 后来 "
    "最近 准备 参加 可能 希望 请问 告诉 觉得 关于 什么 哪里 哪些 那个 这个 记得 知道 一个 一些 "
    "一名 如何 是否 哪种 我的 你的 有关 这次 帮我 可以 时候 你能 一下 还有 一起 回顾 发生 "
    "和 或 或者 以及 与 及 也 分别 对比 比较 而 但是 但 同时 谢谢 感谢 你好 您好 "
    "当天 之间 还在 放在 怎么样 那次".split()
)
WRAPPERS = frozenset(
    "记录 资料 信息 内容 情况 事情 有效 失效 无效 过时 删除 撤销 以前 曾经 那条 这条 旧 "
    "相关 详细 原文 详情 说明 定义 型号 状态 进展 结果".split()
)
SLOT_LABELS = {
    "颜色": "preference:颜色",
    "饮品": "preference:饮品",
    "居住地": "residence",
    "住所": "residence",
}
QUOTED = re.compile(r'《([^《》]{1,80})》|“([^“”]{1,80})”|「([^「」]{1,80})」|"([^"\n]{1,80})"')


@dataclass(frozen=True)
class QueryTerms:
    topics: tuple[tuple[str, tuple[str, ...]], ...]
    literals: tuple[str, ...]
    weak: tuple[str, ...]
    slots: tuple[str, ...]
    category: str | None
    search_terms: tuple[str, ...]


@dataclass(frozen=True)
class Relevance:
    level: Literal["explicit", "weak", "insufficient"]
    basis: str


def analyse(prompt):
    text = prompt.lower()
    literals = tuple(
        dict.fromkeys(next(s for s in match.groups() if s) for match in QUOTED.finditer(text))
    )[:4]
    slots, weak, groups, current = [], [], [], []
    category = None

    def flush():
        if current:
            groups.append(tuple(current))
            current.clear()

    for token in jieba.lcut(text):
        if token in SLOT_LABELS:
            flush()
            slots.append(SLOT_LABELS[token])
        elif token in {"偏好", "喜好", "近期经历"}:
            flush()
            category = "recent" if token == "近期经历" else "preference"
        elif token in WRAPPERS:
            flush()
            weak.append(token)
        elif token in STOP_WORDS or not re.search(r"\w", token):
            flush()
        else:
            current.append(token)
    flush()
    if "近期经历" in text:
        category = "recent"
        groups = [g for g in groups if "".join(g) not in {"近期", "经历", "近期经历"}]
    # "住哪里" is a slot question even though it segments into single words.
    if re.search(r"住哪里|住哪", text):
        slots.append("residence")
        groups = [g for g in groups if "".join(g) != "住"]
    topics = []
    for group in groups:
        phrase = "".join(group)
        if phrase == "历史":
            weak.append(phrase)
            continue
        if len(phrase) < 2:
            continue
        # Search segmentation is only a conjunction inside one topic, never
        # separate permissions for overlapping suffixes of a specific name.
        parts = tuple(
            dict.fromkeys(
                [
                    *group,  # Single-character parts of a name are still required.
                    *(
                        t
                        for word in group
                        for t in jieba.lcut_for_search(word)
                        if len(t) >= 2 and t != phrase and t not in STOP_WORDS and t not in WRAPPERS
                    ),
                ]
            )
        )
        topics.append((phrase, parts))
    if literals:
        topics = []  # Prose around an explicit title must not relax the title.
        slots, category = [], None  # A title such as 《颜色》 is not a preference slot.
    searches = list(literals) or [phrase for phrase, _ in topics]
    if not searches:
        searches = [label for label, slot in SLOT_LABELS.items() if slot in slots]
        if category:
            searches.append("近期经历" if category == "recent" else "喜好")
    return QueryTerms(
        tuple(dict.fromkeys(topics))[:12],
        literals,
        tuple(dict.fromkeys(weak)),
        tuple(dict.fromkeys(slots)),
        category,
        tuple(dict.fromkeys(searches))[:12],
    )


def semantic_text(row):
    text = row["content"]
    if row["kind"] == "context" or row["key"].startswith("episode-step:"):
        try:
            data = json.loads(text)
            return (
                next(
                    (
                        data[k]
                        for k in ("statement", "claim", "topic")
                        if isinstance(data.get(k), str)
                    ),
                    "",
                ).lower()
                if isinstance(data, dict)
                else ""
            )
        except (TypeError, ValueError):
            return ""
    # A free-form key is a label, not evidence for a missing subject in a quote.
    return text.lower()


def assess(query, row):
    text = semantic_text(row)
    if query.slots:
        valid = row["key"] in query.slots or (
            "residence" in query.slots and row["key"] in {"person:residence", "fact:residence"}
        )
        if not valid:
            return Relevance("insufficient", "different_slot")
    if query.category:
        valid = (
            row["key"].startswith("preference:")
            if query.category == "preference"
            else row["kind"] in {"recent_event", "self_experience"}
        )
        if not valid:
            return Relevance("insufficient", "different_category")
    for literal in query.literals:
        if any(literal == next(s for s in m.groups() if s) for m in QUOTED.finditer(text)):
            return Relevance("explicit", "literal_name")
        if (
            row["kind"] == "person"
            and row["key"] == "name"
            and re.fullmatch(r"我(?:叫|的名字是)" + re.escape(literal) + r"[。！!]?", text)
        ):
            return Relevance("explicit", "literal_name")
    for phrase, parts in query.topics:
        if phrase in text or all(part in text for part in parts):
            return Relevance("explicit", "topic")
    if not query.topics and not query.literals and (query.slots or query.category):
        return Relevance("explicit", "short_slot_or_category")
    if any(any(part in text for part in parts) for _, parts in query.topics):
        return Relevance("weak", "topic_fragment_only")
    if any(term in text for term in query.weak):
        return Relevance("weak", "wrapper_only")
    return Relevance("insufficient", "topic_missing")
