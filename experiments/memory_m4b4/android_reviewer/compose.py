"""Make the bundled Android document from pinned, public V2 bytes; no browser storage."""

import base64
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
V2 = HERE.parent / "scenario_review_v2/release/index.html"
PAGE_SHA = "a98eb60142839278dc166ba6e25545c337676c8663e48708eaa91f63bc38afe5"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("V2 integration boundary changed: " + old[:72])
    return text.replace(old, new)


def document():
    raw = V2.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PAGE_SHA:
        raise ValueError("Unexpected V2 page")
    text = raw.decode()
    head, script = text.rsplit("<script>", 1)
    script = script.split("</script>", 1)[0]
    # Rendering, exact step definitions, human validation, CSV and evidence IDs stay verbatim.
    script = (
        script[: script.index("function download(")]
        + script[script.index("function showFinish(") :]
    )
    script = (
        script[: script.index("function save()")] + script[script.index("function checkDraft(") :]
    )
    script = script[: script.index("function start()")] + (HERE / "session.js").read_text()
    script = replace_once(
        script, "expectedStorage = null, savingBlocked = false", "revision = 0, blocked = false"
    )
    script = replace_once(script, "再下载两份结果。", "再生成一个结果包。")
    begin, end = script.index('<button data-export="reply"'), script.index("</p>' : ''}")
    script = (
        script[:begin]
        + '<button data-export="zip" disabled>导出并分享结果</button></div>'
        + script[end + 4 :]
    )
    head = replace_once(head, "帮念晴检查聊天回复</h1>", "念晴 · 记忆评审</h1>")
    head = replace_once(
        head,
        'id="begin">开始或继续</button><button id="restoreStart">导入进度备份',
        'id="begin">开始评审</button><button id="resume">继续上次评审</button><button id="overview">查看评审进度</button><button id="exportHome">导出结果',
    )
    head = replace_once(
        head,
        '<button id="backup">下载进度备份</button><button id="restore">导入备份</button>',
        '<button id="home">保存并回首页</button>',
    )
    head = replace_once(
        head, '<input id="importFile" type="file" accept=".json,application/json" hidden>', ""
    )
    head = replace_once(
        head,
        "</style>",
        """
      body {overflow-wrap:anywhere} button,.choice,summary {min-height:46px}
      header,main {max-width:52rem} #start input {width:100%;margin:8px 0}
      #start .row button {flex:1 1 42%} .line details {display:none}
      @media(max-width:740px){ #history:target{max-height:none} }
    </style>""",
    )
    # Prevent script injection even if an untrusted reviewer types markup in a reason.
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    head = replace_once(
        head,
        "script-src 'unsafe-inline'",
        f"script-src 'sha256-{digest}'; frame-src 'none'; object-src 'none'",
    )
    return head + "<script>" + script + "</script></body></html>"
