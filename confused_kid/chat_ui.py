"""HTML/CSS for the messenger-style UI (chat list, header, bubbles, system chips, gap-map card).

Pure functions that return strings, so they can be unit tested without Streamlit. All user and
model text goes through ``esc`` before it reaches the page.
"""

from __future__ import annotations

import html
import time
from datetime import datetime, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .engine import GapMap

SUBJECT_STYLE = {
    "Physics": ("⚛️", "#4f7df3"),
    "Biology": ("🌱", "#21a179"),
    "Math": ("➗", "#ee8a3c"),
}

LIGHT = {
    "panel": "#ffffff", "header": "#f0f2f5", "wall": "#efeae2", "doodle": "#e2dacd",
    "in": "#ffffff", "out": "#d9fdd3", "text": "#111b21", "meta": "#667781", "tick": "#53bdeb",
    "accent": "#00a884", "border": "#e9edef", "hover": "#f5f6f6", "active": "#f0f2f5",
    "chip": "#ffffff", "chip_text": "#54656f", "info": "#ffeecd", "info_text": "#54656f",
    "ok": "#d9fdd3", "ok_text": "#0a5c36", "warn": "#fff4d6", "warn_text": "#7a5300",
    "err": "#ffe3e0", "err_text": "#8a1c12", "input": "#ffffff", "shadow": "rgba(11,20,26,.13)",
    "track": "rgba(17,27,33,.10)", "muted": "#667781",
}
DARK = {
    "panel": "#111b21", "header": "#202c33", "wall": "#0b141a", "doodle": "#16222a",
    "in": "#202c33", "out": "#005c4b", "text": "#e9edef", "meta": "#8696a0", "tick": "#53bdeb",
    "accent": "#00a884", "border": "#222d34", "hover": "#202c33", "active": "#2a3942",
    "chip": "#182229", "chip_text": "#8696a0", "info": "#182229", "info_text": "#ffd279",
    "ok": "#0f3b2e", "ok_text": "#7ee2b8", "warn": "#3a2f12", "warn_text": "#ffd279",
    "err": "#3d1d1b", "err_text": "#ffb4a9", "input": "#2a3942", "shadow": "rgba(0,0,0,.35)",
    "track": "rgba(233,237,239,.14)", "muted": "#8696a0",
}

NOTICE_CHIPS = {
    "off_topic": ("", "↩️ Off-topic, so the judge skipped it and {name} steered back. Meter unchanged."),
    "meta": ("", "🛡️ {name} stayed in character. The judge skipped this message."),
    "low_confidence": ("warn", "🤔 The judge wasn't sure what you meant, so {name} asked a clarifying question. Meter unchanged."),
    "judge_failed": ("err", "⚠️ The judge is unavailable ({error}). The meter is paused for this turn."),
    "student_fallback": ("err", "⚠️ {name}'s model didn't answer ({error}). Showing a backup reply."),
    "confirmed": ("ok", "✅ The judge confirmed the misconception is addressed. Meter is now {meter}%."),
    "confirmed_keyword": ("ok", "✅ Offline keyword check passed: every key idea has been mentioned. Meter is now "
                                "{meter}%. It can't tell right from wrong; pick an AI model for a real judge."),
}
QUIZ_CHIPS = {
    **NOTICE_CHIPS,
    "low_confidence": ("warn", "🤔 The judge wasn't sure what you meant, so {name} asked you to clarify. No attempt used."),
    "confirmed": ("ok", "✅ The judge confirmed your answer is correct. Exam readiness is now {meter}%."),
    "confirmed_keyword": ("ok", "✅ Offline keyword check passed: your answer mentions the expected points. Exam "
                                "readiness is now {meter}%. It can't tell right from wrong; pick an AI model for real grading."),
    "skipped": ("", "⏭️ Skipped. This topic goes on your review list."),
    "moved_on": ("warn", "➡️ Not quite yet, so moving on. This topic goes on your review list."),
}


def esc(text: str) -> str:
    return html.escape(text or "").replace("\n", "<br>")


def fmt_time(ts: float, tz: str | None) -> str:
    try:
        zone = ZoneInfo(tz) if tz else None
    except Exception:
        zone = None
    try:
        dt = datetime.fromtimestamp(ts, zone) if zone else datetime.fromtimestamp(ts).astimezone()
    except (OSError, OverflowError, ValueError):  # e.g. Windows can't convert pre-1970 local times
        dt = datetime.fromtimestamp(ts, timezone.utc)
    return dt.strftime("%I:%M %p").lstrip("0")


def _wallpaper(color: str) -> str:
    """Original doodle tile (math/science symbols) as a CSS url() data URI."""
    c = color
    svg = f"""<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160' viewBox='0 0 160 160'>
<g fill='none' stroke='{c}' stroke-width='1.3' stroke-linecap='round' stroke-linejoin='round'>
<circle cx='22' cy='24' r='7'/><ellipse cx='22' cy='24' rx='15' ry='5' transform='rotate(30 22 24)'/>
<path d='M70 14 l8 14 h-16 z'/><path d='M118 18 q6 -8 12 0 t12 0'/><path d='M30 78 h14 M37 71 v14'/>
<path d='M92 70 l4 8 l9 1 l-7 6 l2 9 l-8 -5 l-8 5 l2 -9 l-7 -6 l9 -1 z'/><rect x='128' y='66' width='16' height='16' rx='3'/>
<path d='M14 132 l16 -16 l5 5 l-16 16 h-5 z'/><circle cx='78' cy='128' r='3'/><circle cx='88' cy='138' r='2'/>
<path d='M122 120 c0 -8 14 -8 14 0 c0 6 -7 6 -7 12'/><circle cx='129' cy='140' r='1'/></g>
<g fill='{c}' font-family='Georgia,serif' font-size='15'><text x='52' y='56'>π</text><text x='140' y='46'>÷</text>
<text x='50' y='108'>√</text><text x='104' y='112'>Σ</text><text x='8' y='106'>∞</text></g></svg>"""
    return f'url("data:image/svg+xml,{quote(svg)}")'


def global_css(p: dict) -> str:
    v = "\n".join(f"  --ck-{k.replace('_', '-')}: {val};" for k, val in p.items())
    return f"""<style>
:root {{
{v}
  --ck-font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Helvetica, Arial, sans-serif;
}}
/* ---------- app chrome ---------- */
/* Streamlit's header is a full-width layer over our chat header: make it click-through,
   except for the sidebar toggle. */
[data-testid="stHeader"], [data-testid="stHeader"] * {{ background: transparent; pointer-events: none; }}
[data-testid="stExpandSidebarButton"], [data-testid="stExpandSidebarButton"] * {{ pointer-events: auto; }}
/* Hide Deploy and Streamlit's own menu, but keep the toolbar: it holds the sidebar toggle. */
[data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"],
[data-testid="stDecoration"] {{ display: none; }}
[data-testid="stHeader"] [data-testid="stExpandSidebarButton"] {{ background: var(--ck-panel); border-radius: 50%; box-shadow: 0 1px 3px var(--ck-shadow); }}
.stMain {{ background-color: var(--ck-wall); background-image: {_wallpaper(p["doodle"])}; background-size: 280px; }}
[data-testid="stMainBlockContainer"] {{ max-width: 100%; padding: 0 0 12px; }}
[data-testid="stMainBlockContainer"] > div > [data-testid="stVerticalBlock"] {{ gap: 0; }}
[data-testid="stBottom"] > div {{ background: var(--ck-header); }}
[data-testid="stBottomBlockContainer"] {{ max-width: 100%; padding: 10px 16px 12px; }}
[data-testid="stChatInput"] {{ border-radius: 24px; background: var(--ck-input); border: 1px solid var(--ck-border); }}
[data-testid="stChatInput"] textarea {{ font-family: var(--ck-font); font-size: 15px; }}
[data-testid="stChatInputSubmitButton"] {{ background: var(--ck-accent) !important; color: #fff !important; border-radius: 50%; }}
[data-testid="stChatInputSubmitButton"]:disabled {{ background: var(--ck-track) !important; color: var(--ck-meta) !important; }}
/* Keep the chat crisp while a turn is processing (Streamlit fades stale elements by default). */
[data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}
[data-testid="stSidebar"] {{ background: var(--ck-panel); border-right: 1px solid var(--ck-border); }}
[data-testid="stSidebarContent"] {{ padding-top: 0; }}
[data-testid="stSidebarUserContent"] {{ padding-top: 8px; }}
.ck, .ck * {{ font-family: var(--ck-font); box-sizing: border-box; }}
.ck {{ color: var(--ck-text); }}

/* ---------- conversation header (sticky) ---------- */
/* Streamlit wraps keyed containers in a same-size div, so the wrapper is what must stick. */
[data-testid="stLayoutWrapper"]:has(> .st-key-chathead), .st-key-chathead {{ position: sticky; top: 0; z-index: 100; }}
.st-key-chathead {{ background: var(--ck-header); box-shadow: 0 1px 3px var(--ck-shadow); gap: 0 !important; }}
.st-key-chathead [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap; gap: 12px; align-items: center;
  padding: 8px 16px; }}
.st-key-chathead [data-testid="stColumn"] {{ min-width: 0 !important; }}
.st-key-chathead [data-testid="stColumn"]:last-child {{ flex: 0 0 40px !important; width: 40px !important; }}
.st-key-chathead [data-testid="stPopover"] button {{ border: none; background: transparent; font-size: 20px; }}
.stApp:has([data-testid="stSidebar"][data-collapsed="true"]) .st-key-chathead [data-testid="stHorizontalBlock"] {{ padding-left: 60px; }}
.hd {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
.av {{ flex: none; width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center;
  font-size: 21px; color: #fff; position: relative; }}
.av.lg {{ width: 42px; height: 42px; }}
.av .sub {{ position: absolute; right: -3px; bottom: -3px; width: 20px; height: 20px; border-radius: 50%;
  display: grid; place-items: center; font-size: 11px; background: var(--ck-panel); box-shadow: 0 0 0 2px var(--ck-header); }}
.hd-name {{ font-size: 16px; font-weight: 600; line-height: 21px; }}
.hd-status {{ font-size: 13px; color: var(--ck-meta); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.hd-status .typing-text {{ color: var(--ck-accent); font-weight: 500; }}
.hm {{ min-width: 170px; }}
.hm-row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 12px; color: var(--ck-meta); }}
.hm-val {{ font-size: 15px; font-weight: 700; color: var(--ck-text); font-variant-numeric: tabular-nums; }}
.hm-track {{ height: 8px; border-radius: 99px; background: var(--ck-track); overflow: hidden; margin: 4px 0 3px; }}
.hm-fill {{ height: 100%; border-radius: 99px; background: linear-gradient(90deg, #f4a261, var(--ck-accent));
  animation: ck-grow .9s cubic-bezier(.2,.8,.2,1) both; }}
@keyframes ck-grow {{ from {{ width: var(--from); }} to {{ width: var(--to); }} }}
.hm-steps {{ display: flex; justify-content: space-between; font-size: 10.5px; color: var(--ck-meta); }}
.hm-steps .on {{ color: var(--ck-text); font-weight: 600; }}
.pin {{ display: flex; gap: 10px; align-items: flex-start; background: var(--ck-panel); border-top: 1px solid var(--ck-border);
  padding: 8px 16px; font-size: 13px; color: var(--ck-meta); }}
.pin b {{ color: var(--ck-text); font-weight: 600; }}
.pin .bar {{ width: 3px; align-self: stretch; border-radius: 3px; background: var(--ck-accent); flex: none; }}

/* ---------- messages ---------- */
.cv {{ display: flex; flex-direction: column; padding: 12px max(4%, 16px) 20px; }}
.msg {{ display: flex; margin: 3px 0; }}
.msg.in {{ justify-content: flex-start; }}
.msg.out {{ justify-content: flex-end; }}
.msg + .msg {{ margin-top: 10px; }}
.bubble {{ position: relative; max-width: min(68%, 620px); padding: 6px 9px 7px; border-radius: 8px;
  box-shadow: 0 1px .5px var(--ck-shadow); font-size: 14.5px; line-height: 20px; color: var(--ck-text);
  overflow-wrap: anywhere; animation: ck-pop .18s ease-out both; }}
@keyframes ck-pop {{ from {{ transform: translateY(4px) scale(.98); opacity: 0; }} to {{ transform: none; opacity: 1; }} }}
.msg.in .bubble {{ background: var(--ck-in); border-top-left-radius: 0; }}
.msg.out .bubble {{ background: var(--ck-out); border-top-right-radius: 0; }}
.msg.in .bubble::before, .msg.out .bubble::after {{ content: ""; position: absolute; top: 0; width: 8px; height: 13px; }}
.msg.in .bubble::before {{ left: -8px; background: var(--ck-in); clip-path: polygon(0 0, 100% 0, 100% 100%); }}
.msg.out .bubble::after {{ right: -8px; background: var(--ck-out); clip-path: polygon(0 0, 100% 0, 0 100%); }}
.meta {{ float: right; position: relative; top: 7px; margin-left: 12px; font-size: 11px; line-height: 15px;
  color: var(--ck-meta); white-space: nowrap; }}
.ticks {{ color: var(--ck-tick); margin-left: 3px; letter-spacing: -3px; font-weight: 700; }}
.ticks.sent {{ color: var(--ck-meta); letter-spacing: 0; }}
.typing {{ display: inline-flex; gap: 4px; padding: 6px 4px 2px; }}
.typing i {{ width: 7px; height: 7px; border-radius: 50%; background: var(--ck-meta); opacity: .4;
  animation: ck-dot 1.2s infinite ease-in-out; }}
.typing i:nth-child(2) {{ animation-delay: .15s; }} .typing i:nth-child(3) {{ animation-delay: .3s; }}
@keyframes ck-dot {{ 0%, 60%, 100% {{ opacity: .35; transform: none; }} 30% {{ opacity: 1; transform: translateY(-3px); }} }}
.sys {{ align-self: center; max-width: min(86%, 560px); text-align: center; font-size: 12.5px; line-height: 17px;
  padding: 5px 12px 6px; border-radius: 8px; margin: 8px 0 4px; box-shadow: 0 1px .5px var(--ck-shadow);
  background: var(--ck-chip); color: var(--ck-chip-text); }}
.sys.info {{ background: var(--ck-info); color: var(--ck-info-text); }}
.sys.ok {{ background: var(--ck-ok); color: var(--ck-ok-text); font-weight: 500; }}
.sys.warn {{ background: var(--ck-warn); color: var(--ck-warn-text); }}
.sys.err {{ background: var(--ck-err); color: var(--ck-err-text); }}
.sys.date {{ text-transform: uppercase; font-size: 12px; letter-spacing: .02em; }}
.sys.verdict {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 11.5px; opacity: .9; }}

/* ---------- chat list (sidebar) ---------- */
.side-top {{ display: flex; align-items: center; justify-content: space-between; padding: 6px 2px 2px; }}
.side-title {{ font-size: 22px; font-weight: 700; color: var(--ck-text); }}
.side-sub {{ font-size: 12.5px; color: var(--ck-meta); margin: 0 2px 10px; }}
.side-label {{ font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase;
  color: var(--ck-accent); margin: 14px 2px 6px; }}
.side-empty {{ font-size: 13px; color: var(--ck-meta); padding: 10px 4px; }}
[class*="st-key-new_"] button {{ border-radius: 999px; padding: 4px 10px; min-height: 34px; }}
[class*="st-key-lrow_"] {{ position: relative; gap: 0 !important; }}
[class*="st-key-lbtn_"] {{ position: absolute !important; inset: 0; z-index: 3; }}
[class*="st-key-lbtn_"] button {{ width: 100%; height: 100%; opacity: 0; cursor: pointer; }}
.row {{ display: flex; gap: 12px; align-items: center; padding: 10px 10px; border-radius: 10px; }}
[class*="st-key-lrow_"]:hover .row {{ background: var(--ck-hover); }}
.row.active {{ background: var(--ck-active) !important; }}
.row-main {{ flex: 1; min-width: 0; border-bottom: 1px solid var(--ck-border); padding-bottom: 10px; margin-bottom: -10px; }}
.row-top, .row-bot {{ display: flex; justify-content: space-between; gap: 8px; align-items: center; }}
.row-title {{ font-size: 15.5px; color: var(--ck-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.row-time {{ font-size: 11.5px; color: var(--ck-meta); flex: none; }}
.row-prev {{ font-size: 13.5px; color: var(--ck-meta); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.badge {{ flex: none; min-width: 20px; height: 20px; padding: 0 6px; border-radius: 99px; font-size: 11.5px;
  font-weight: 700; display: grid; place-items: center; background: var(--ck-accent); color: #fff; }}
.badge.done {{ background: transparent; color: var(--ck-accent); font-size: 15px; padding: 0; }}

/* ---------- home ---------- */
.stApp:has(.home) .stMain {{ background-image: none; background-color: var(--ck-header); }}
.home {{ text-align: center; max-width: 620px; margin: 9vh auto 18px; padding: 0 16px; }}
.home-art {{ position: relative; width: 150px; height: 150px; margin: 0 auto 26px; border-radius: 50%;
  background: radial-gradient(circle at 30% 30%, #fff6e5, #ffd9a8); display: grid; place-items: center; font-size: 74px; }}
.home-art span {{ position: absolute; background: var(--ck-out); color: var(--ck-text); border-radius: 14px; font-size: 22px;
  padding: 4px 10px; box-shadow: 0 2px 6px var(--ck-shadow); }}
.home-art .b1 {{ right: -38px; top: 6px; border-bottom-left-radius: 2px; }}
.home-art .b2 {{ left: -30px; bottom: 16px; background: var(--ck-in); border-bottom-right-radius: 2px; }}
.home h1 {{ font-size: 32px; font-weight: 300; color: var(--ck-text); margin: 0 0 12px; padding: 0; }}
.home p {{ font-size: 14.5px; line-height: 21px; color: var(--ck-meta); margin: 0 auto; }}
.home-steps {{ display: flex; justify-content: center; flex-wrap: wrap; gap: 8px; margin: 26px auto 0; max-width: 680px; }}
.home-steps div {{ background: var(--ck-panel); border: 1px solid var(--ck-border); border-radius: 999px; padding: 6px 14px;
  font-size: 13px; color: var(--ck-text); }}
.home-foot {{ text-align: center; font-size: 13px; color: var(--ck-meta); margin: 28px 0 10px; }}
.st-key-homepick {{ max-width: 620px; margin: 0 auto; padding: 0 16px; }}
.st-key-homepick button {{ border-radius: 14px; min-height: 64px; background: var(--ck-panel); font-size: 15px; }}
.st-key-alertbar {{ max-width: 620px; margin: 10px auto 0; padding: 0 16px; align-items: center; }}

/* ---------- gap map card ---------- */
.st-key-gapcard {{ background: var(--ck-in); border-radius: 12px; box-shadow: 0 1px 3px var(--ck-shadow);
  width: calc(100% - 2 * max(4%, 16px)); max-width: 720px; margin: 4px auto 28px; padding: 16px 18px 18px; gap: 10px !important; }}
.gm-head {{ display: flex; gap: 12px; align-items: center; }}
.gm-icon {{ width: 42px; height: 42px; border-radius: 12px; display: grid; place-items: center; font-size: 22px; background: var(--ck-ok); }}
.gm-title {{ font-size: 17px; font-weight: 700; }}
.gm-sub {{ font-size: 13px; color: var(--ck-meta); }}
.gm-banner {{ margin: 14px 0 4px; padding: 10px 12px; border-radius: 10px; font-size: 14px; font-weight: 600; }}
.gm-banner.ok {{ background: var(--ck-ok); color: var(--ck-ok-text); }}
.gm-banner.warn {{ background: var(--ck-warn); color: var(--ck-warn-text); }}
.gm-quote {{ margin: 10px 0 0; padding: 8px 12px; border-left: 3px solid var(--ck-accent); background: var(--ck-header);
  border-radius: 0 8px 8px 0; font-size: 13.5px; }}
.gm-quote small {{ display: block; color: var(--ck-meta); font-size: 11.5px; text-transform: uppercase; letter-spacing: .04em; margin-bottom: 2px; }}
.ck ul.gm-points {{ list-style: none; padding: 0 !important; margin: 14px 0 0 !important; display: grid; gap: 8px; }}
.gm-points li {{ display: flex; gap: 10px; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--ck-border); margin: 0; }}
.gm-points li.covered {{ background: var(--ck-ok); border-color: transparent; }}
.gm-points li.missing {{ background: var(--ck-err); border-color: transparent; }}
.gm-points .dot {{ flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center;
  font-size: 12px; font-weight: 700; color: #fff; background: var(--ck-meta); margin-top: 1px; }}
.gm-points li.covered .dot {{ background: var(--ck-accent); }}
.gm-points li.missing .dot {{ background: #e5534b; }}
.gm-points li.partial {{ background: var(--ck-warn); border-color: transparent; }}
.gm-points li.partial .dot {{ background: #e9b949; }}
.gm-topics {{ margin-top: 12px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
.gm-topics small {{ width: 100%; color: var(--ck-meta); font-size: 11.5px; text-transform: uppercase; letter-spacing: .04em; }}
.gm-topics span {{ background: var(--ck-err); color: var(--ck-err-text); border-radius: 999px; padding: 3px 10px; font-size: 12.5px; }}
.gm-topics span.nr {{ background: var(--ck-header); color: var(--ck-meta); }}
.gm-points .gm-details {{ margin-top: 6px; font-size: 13px; }}
.syl-sum {{ display: flex; gap: 12px; align-items: center; }}
.syl-sum .gm-icon {{ background: var(--ck-info); }}

/* ---------- syllabus page ---------- */
.st-key-sylpage {{ background: var(--ck-in); border-radius: 12px; box-shadow: 0 1px 3px var(--ck-shadow);
  width: calc(100% - 2 * max(4%, 16px)); max-width: 860px; margin: 18px auto 28px; padding: 18px 20px 20px; }}
.st-key-sylpage button {{ border-radius: 999px; }}
.syl-title {{ font-size: 22px; font-weight: 700; margin: 0 0 4px; }}
.syl-sub {{ font-size: 13.5px; color: var(--ck-meta); line-height: 19px; }}
.syl-step {{ font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; color: var(--ck-accent); margin: 10px 0 2px; }}
.gm-points b {{ font-size: 14px; }}
.gm-points p {{ margin: 2px 0 0; font-size: 13px; line-height: 18px; opacity: .85; }}
.gm-points small {{ display: block; margin-top: 4px; font-size: 12px; font-style: italic; opacity: .8; }}
.gm-stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 14px; }}
.gm-stats div {{ background: var(--ck-header); border-radius: 10px; padding: 8px 10px; }}
.gm-stats b {{ display: block; font-size: 20px; font-variant-numeric: tabular-nums; }}
.gm-stats span {{ font-size: 11.5px; color: var(--ck-meta); }}
.gm-details {{ margin-top: 12px; font-size: 13.5px; }}
.gm-details summary {{ cursor: pointer; color: var(--ck-accent); font-weight: 600; }}
.gm-details p {{ margin: 8px 0 0; line-height: 20px; }}
.gm-chart-title {{ font-size: 13px; font-weight: 600; margin-top: 4px; }}
.st-key-gapcard button {{ border-radius: 999px; }}

@media (max-width: 640px) {{
  .bubble {{ max-width: 85%; }}
  .hm {{ min-width: 64px; }}
  .hm-steps {{ display: none; }}
  .pin {{ font-size: 12px; padding: 6px 12px; }}
  .pin .pin-extra {{ display: none; }}
  .hm-row span:first-child {{ display: none; }}
  .hm-row {{ justify-content: flex-end; }}
  .st-key-homepick button {{ min-height: 48px; }}
  .home {{ margin-top: 5vh; }}
  .home-art {{ width: 120px; height: 120px; font-size: 60px; }}
  .gm-stats {{ grid-template-columns: repeat(2, 1fr); }}
  .home h1 {{ font-size: 26px; }}
}}
</style>"""


# --------------------------------------------------------------------------- pieces
_COURSE_COLORS = ["#7c5cdb", "#d9534f", "#2b8fd6", "#c2791b", "#1f9d8b", "#b5487d", "#5a6fd6", "#3f8f3f"]


def subject_style(subject: str) -> tuple[str, str]:
    """Icon and colour for a built-in subject, or a stable colour per syllabus course."""
    if subject in SUBJECT_STYLE:
        return SUBJECT_STYLE[subject]
    return "📘", _COURSE_COLORS[sum(map(ord, subject)) % len(_COURSE_COLORS)]


def avatar(subject: str, size: str = "", face: str = "🧒") -> str:
    icon, color = subject_style(subject)
    return (f'<div class="av {size}" style="background:linear-gradient(135deg,{color},{color}cc)">{face}'
            f'<span class="sub">{icon}</span></div>')


def header_identity_html(sess, status: str = "online") -> str:
    p = sess.persona
    if status == "typing":
        status_html = '<span class="typing-text">typing…</span>'
    elif not sess.is_active:
        status_html = "quiz finished" if sess.kind == "quiz" else "lesson finished"
    else:
        status_html = f"online · {esc(sess.context)}"
    return (f'<div class="ck hd">{avatar(sess.subject_label, "lg", p.avatar)}<div style="min-width:0">'
            f'<div class="hd-name">{esc(p.name)}</div><div class="hd-status">{status_html}</div></div></div>')


def header_meter_html(sess, anim_from: int | None = None) -> str:
    steps_html = ""
    if sess.meter_steps:
        labels, reached = sess.meter_steps
        steps_html = '<div class="hm-steps">' + "".join(
            f'<span class="{"on" if i <= reached else ""}">{lab}</span>' for i, lab in enumerate(labels)) + "</div>"
    else:
        steps_html = f'<div class="hm-steps"><span class="on">{esc(sess.meter_caption.split(" · ")[0])}</span></div>'
    start = sess.meter if anim_from is None else anim_from
    return (f'<div class="ck hm" title="{esc(sess.meter_caption)}. Rises only when the judge confirms.">'
            f'<div class="hm-row"><span>{esc(sess.meter_label)}</span>'
            f'<span class="hm-val">{sess.meter}%</span></div><div class="hm-track"><div class="hm-fill" '
            f'style="--from:{start}%;--to:{sess.meter}%;width:{sess.meter}%"></div></div>{steps_html}</div>')


def pin_html(sess) -> str:
    label = "Quiz" if sess.kind == "quiz" else "Your mission"
    first, _, rest = sess.mission.partition(". ")
    return (f'<div class="ck pin"><div class="bar"></div><div><b>{label}:</b> {esc(first)}. '
            f'<span class="pin-extra">{esc(rest)}</span></div></div>')


def chip(text: str, kind: str = "") -> str:
    return f'<div class="sys {kind}">{text}</div>'


def _bubble(text: str, side: str, time_str: str, ticks: str = "") -> str:
    tick_html = ""
    if side == "out":
        tick_html = '<span class="ticks sent">✓</span>' if ticks == "sent" else '<span class="ticks">✓✓</span>'
    return (f'<div class="msg {side}"><div class="bubble">{esc(text)}'
            f'<span class="meta">{time_str}{tick_html}</span></div></div>')


def typing_bubble() -> str:
    return '<div class="msg in"><div class="bubble"><span class="typing"><i></i><i></i><i></i></span></div></div>'


def notice_chips(turn, name: str, show_judge: bool, mode: str = "teach") -> str:
    chips = QUIZ_CHIPS if mode == "quiz" else NOTICE_CHIPS
    out = []
    for ev in turn.events:
        if ev == "confirmed" and turn.verdict is not None and turn.verdict.source == "keyword":
            ev = "confirmed_keyword"
        if ev in chips:
            kind, template = chips[ev]
            err = turn.errors.get(ev) or turn.error or "unknown error"
            text = template.format(name=esc(name), meter=turn.meter_after,
                                   error=esc(err.rstrip(".")))
            out.append(chip(text, kind))
    if show_judge and turn.verdict is not None:
        v = turn.verdict
        missing = ", ".join(v.missing_points) or "none"
        out.append(chip(f"judge → resolved={str(v.resolved).lower()} · confidence={v.confidence:.2f} · "
                        f"missing_points=[{esc(missing)}]", "verdict"))
    return "".join(out)


def pending_html(text: str, tz: str | None) -> str:
    """The teacher's just-sent message (single grey tick) plus the student's typing dots."""
    return (f'<div class="ck cv" style="padding-top:0">{_bubble(text, "out", fmt_time(time.time(), tz), ticks="sent")}'
            f'{typing_bubble()}</div>')


def conversation_html(sess, tz: str | None, show_judge: bool) -> str:
    """The whole chat as one HTML block."""
    name = sess.persona.name
    parts = ['<div class="ck cv">', chip("Today", "date"), chip(esc(sess.intro_chip), "info")]
    for turn in sess.turns:
        when = fmt_time(turn.at, tz)
        if turn.role == "teacher":
            parts.append(_bubble(turn.text, "out", when))
            parts.append(notice_chips(turn, name, show_judge, sess.kind))
        else:
            parts.append(_bubble(turn.text, "in", when))
    if not sess.is_active:
        if sess.kind == "quiz":
            reason = f"📝 Quiz finished: {sess.correct}/{len(sess.quiz.questions)} answers confirmed correct."
            ok = sess.correct == len(sess.quiz.questions)
        else:
            reason = {"understood": f"🎉 {esc(name)} gets it now! Lesson complete.",
                      "max_turns": "⏱️ Out of teaching turns. Lesson over."}.get(sess.end_reason or "", "Lesson ended.")
            ok = sess.end_reason == "understood"
        parts.append(chip(reason, "ok" if ok else ""))
    parts.append("</div>")
    return "".join(parts)


def chat_row_html(sess, tz: str | None, active: bool) -> str:
    p = sess.persona
    last = sess.turns[-1]
    prefix = "You: " if last.role == "teacher" else f"{p.name}: "
    preview = ("🗺️ Gap map ready · " if not sess.is_active else "") + prefix + last.text
    if sess.kind == "quiz":
        total = len(sess.quiz.questions)
        done = not sess.is_active and sess.correct == total
        badge = ('<span class="badge done" title="All correct">✓✓</span>' if done
                 else f'<span class="badge" title="Correct answers">{sess.correct}/{total}</span>' if sess.correct else "")
        title = f"📝 {sess.title}"
    else:
        badge = ('<span class="badge done" title="Understood">✓✓</span>' if sess.end_reason == "understood"
                 else f'<span class="badge" title="Understanding meter">{sess.meter}%</span>' if sess.meter else "")
        title = sess.title
    return (f'<div class="ck row {"active" if active else ""}">{avatar(sess.subject_label, "", p.avatar)}<div class="row-main">'
            f'<div class="row-top"><span class="row-title">{esc(title)}</span>'
            f'<span class="row-time">{fmt_time(last.at, tz)}</span></div>'
            f'<div class="row-bot"><span class="row-prev">{esc(preview)}</span>{badge}</div></div></div>')


def gap_map_html(gm: GapMap, name: str, last_student_line: str | None) -> str:
    ok = gm.end_reason == "understood"
    reason = {"max_turns": "Out of turns. ", "ended_by_user": "Lesson ended. "}.get(gm.end_reason or "", "")
    banner = f'<div class="gm-banner {"ok" if ok else "warn"}">{"" if ok else reason}{esc(gm.headline)}</div>'
    quote_html = ""
    if ok and last_student_line:
        quote_html = f'<div class="gm-quote"><small>{esc(name)} says</small>{esc(last_student_line)}</div>'
    marks = {"covered": "✓", "missing": "✕", "unassessed": "–"}
    items = []
    for p in gm.points:
        if p["status"] == "covered":
            note = f"Landed on turn {p['first_covered_turn']}" if p["first_covered_turn"] else "Landed"
        elif p["status"] == "missing":
            note = f"Still missing. {name} would ask: “{p['student_question']}”"
        else:
            note = "Not reached yet"
        items.append(f'<li class="{p["status"]}"><span class="dot">{marks[p["status"]]}</span><div>'
                     f'<b>{esc(p["id"].replace("_", " ").capitalize())}</b><p>{esc(p["text"])}</p>'
                     f'<small>{esc(note)}</small></div></li>')
    s = gm.stats
    stats = [(gm.teacher_turns, "teaching turns"), (f"{gm.covered}/{len(gm.points)}", "key ideas landed"),
             (s["clarifications"], "clarifications"),
             (s["off_topic"] + s["meta"] + s["judge_failures"] + s["student_fallbacks"], "off-topic / fallbacks")]
    stats_html = "".join(f"<div><b>{v}</b><span>{lab}</span></div>" for v, lab in stats)
    return (f'<div class="ck"><div class="gm-head"><div class="gm-icon">🗺️</div><div>'
            f'<div class="gm-title">Gap map</div><div class="gm-sub">{esc(gm.subject)} · {esc(gm.concept)} · '
            f'meter {gm.meter}%</div></div></div>{banner}'
            f'<div class="gm-quote"><small>{esc(name)}\'s hidden misconception</small>“{esc(gm.misconception)}”</div>'
            f'{quote_html}<ul class="gm-points">{"".join(items)}</ul><div class="gm-stats">{stats_html}</div>'
            f'<details class="gm-details"><summary>The correct idea'
            f'{" (AI-generated: check it against your course notes)" if gm.ai_generated else ""}</summary>'
            f'<p>{esc(gm.correct_idea)}</p></details>'
            f'<div class="gm-chart-title" style="margin-top:14px">Turn by turn: judge confidence (dots) '
            f'and the meter (line)</div></div>')


def home_html(name: str) -> str:
    return (f'<div class="ck home"><div class="home-art">🧒<span class="b1">🤔</span><span class="b2">?</span></div>'
            f'<h1>Teach {esc(name)} something</h1>'
            f'<p>{esc(name)} is 11, curious, and secretly wrong about one thing. Chat with him, figure out what '
            f'he really believes, and fix it. An independent judge decides when he actually gets it.</p></div>')


def home_steps_html(n_misconceptions: int, subjects: list[str]) -> str:
    return (f'<div class="ck home-steps"><div>🎯 {n_misconceptions} hidden misconceptions</div>'
            f'<div>📚 {" · ".join(esc(s) for s in subjects)}</div><div>⚖️ Judge-gated meter</div>'
            f'<div>🗺️ Gap map at the end</div></div>'
            f'<div class="ck home-foot">🔒 Only the judge can raise the understanding meter.</div>')


def quiz_gap_html(gm, name: str) -> str:
    ok = gm.correct == gm.total
    banner = f'<div class="gm-banner {"ok" if ok else "warn"}">{esc(gm.headline)}</div>'
    weak = ""
    if gm.weak_topics:
        weak = ('<div class="gm-topics"><small>Topics to review</small>'
                + "".join(f"<span>{esc(t)}</span>" for t in gm.weak_topics) + "</div>")
    if gm.not_reached:
        weak += ('<div class="gm-topics"><small>Not reached</small>'
                 + "".join(f'<span class="nr">{esc(t)}</span>' for t in gm.not_reached) + "</div>")
    cls = {"correct": "covered", "partial": "partial", "missed": "missing", "skipped": "missing", "unanswered": "unassessed"}
    mark = {"correct": "✓", "partial": "½", "missed": "✕", "skipped": "»", "unanswered": "–"}
    label = {"correct": "Correct", "partial": "Partly right", "missed": "Not yet", "skipped": "Skipped",
             "unanswered": "Not reached"}
    items = []
    for i, it in enumerate(gm.items, 1):
        detail = ""
        if it["status"] != "correct" and it["missing"]:
            detail += f"<small>Missing: {esc('; '.join(it['missing']))}</small>"
        if it["covered"] and it["status"] != "correct":
            detail += f"<small>Covered: {esc('; '.join(it['covered']))}</small>"
        if it["model_answer"]:
            key_note = " (AI-generated: check it against your notes)" if getattr(gm, "ai_generated", False) else ""
            detail += (f'<details class="gm-details"><summary>Model answer{key_note}</summary>'
                       f'<p>{esc(it["model_answer"])}</p></details>')
        items.append(f'<li class="{cls[it["status"]]}"><span class="dot">{mark[it["status"]]}</span><div>'
                     f'<b>Q{i}. {esc(it["question"])}</b><p>{esc(it["topic"])} · {label[it["status"]]}</p>{detail}</div></li>')
    s = gm.stats
    stats = [(gm.teacher_turns, "answers sent"), (f"{gm.correct}/{gm.total}", "confirmed correct"),
             (s["clarifications"], "clarifications"),
             (s["off_topic"] + s["meta"] + s["judge_failures"] + s["student_fallbacks"], "off-topic / fallbacks")]
    stats_html = "".join(f"<div><b>{v}</b><span>{lab}</span></div>" for v, lab in stats)
    return (f'<div class="ck"><div class="gm-head"><div class="gm-icon">📝</div><div>'
            f'<div class="gm-title">Quiz gap map</div><div class="gm-sub">{esc(gm.context)} · readiness {gm.meter}%'
            f'</div></div></div>{banner}{weak}<ul class="gm-points">{"".join(items)}</ul>'
            f'<div class="gm-stats">{stats_html}</div>'
            f'<div class="gm-chart-title" style="margin-top:14px">Answer by answer: judge confidence (dots) '
            f'and exam readiness (line)</div></div>')


def syllabus_summary_html(syl) -> str:
    n_sem, n_course, n_unit, n_topic = syl.counts
    return (f'<div class="ck syl-sum"><div class="gm-icon">📚</div><div><div class="gm-title">{esc(syl.title)}</div>'
            f'<div class="gm-sub">{n_sem} semester{"s" * (n_sem != 1)} · {n_course} course{"s" * (n_course != 1)} · '
            f'{n_unit} units · {n_topic} topics{" · " + esc(syl.source) if syl.source else ""}</div></div></div>')
