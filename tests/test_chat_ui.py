from conftest import ScriptedJudge, verdict

from confused_kid import chat_ui as ui
from confused_kid.engine import TeachingSession
from confused_kid.mock import MockStudent


def _session(m, *verdicts):
    return TeachingSession(m, MockStudent(), ScriptedJudge(*verdicts))


def test_user_and_model_text_is_escaped(falling):
    s = _session(falling, verdict(False, 0.9, ["air_resistance"]))
    s.teach('Gravity <script>alert("x")</script> & <b>mass</b>')
    s.turns[-1].text = "<img src=x onerror=alert(1)>"     # a hostile model reply
    html = ui.conversation_html(s, "Milo", "UTC", show_judge=True)
    assert "<script>" not in html and "<img" not in html and "<b>mass" not in html
    assert "&lt;script&gt;" in html and "&amp;" in html


def test_bubbles_chips_and_ticks(falling):
    s = _session(falling, verdict(True, 0.9))
    s.teach("hi milo")                                   # off-topic: no judge call
    s.teach("Gravity pulls equally hard per kilogram.")  # confirmed
    html = ui.conversation_html(s, "Milo", "UTC", show_judge=False)
    assert html.count('class="msg out"') == 2 and html.count('class="msg in"') == 3
    assert "Off-topic" in html and "Meter is now 50%" in html and 'class="sys ok"' in html
    assert "✓✓" in html


def test_pending_message_has_single_tick_and_typing_dots():
    html = ui.pending_html("Hello <there>", "UTC")
    assert 'class="ticks sent">✓<' in html and 'class="typing"' in html and "&lt;there&gt;" in html


def test_chat_row_badges(falling):
    s = _session(falling, verdict(True, 0.9), verdict(True, 0.9))
    assert 'class="badge' not in ui.chat_row_html(s, "Milo", None, active=False)
    s.teach("Everything falls at the same rate.")
    assert ">50%<" in ui.chat_row_html(s, "Milo", None, active=True)
    s.teach("Only air resistance differs.")
    row = ui.chat_row_html(s, "Milo", None, active=False)
    assert "badge done" in row and "Gap map ready" in row


def test_header_meter_and_typing_status(falling):
    s = _session(falling)
    assert "typing…" in ui.header_identity_html(s, "Milo", status="typing")
    assert "online" in ui.header_identity_html(s, "Milo")
    meter = ui.header_meter_html(s, anim_from=0)
    assert "0%" in meter and "--from:0%" in meter


def test_gap_map_card_lists_every_key_point(falling):
    s = _session(falling, verdict(False, 0.9, ["air_resistance"]))
    s.teach("Everything falls at the same rate.")
    s.end()
    card = ui.gap_map_html(s.gap_map(), "Milo", None)
    for kp in falling.key_points:
        assert ui.esc(kp.text) in card
    assert 'class="missing"' in card and 'class="covered"' in card


def test_fmt_time_handles_bad_timezone():
    assert ui.fmt_time(0, "Not/AZone")
    assert ui.fmt_time(0, "UTC") == "12:00 AM"


def test_both_palettes_define_the_same_tokens():
    assert ui.LIGHT.keys() == ui.DARK.keys()
    css = ui.global_css(ui.DARK)
    assert "--ck-wall: #0b141a" in css and "data:image/svg+xml" in css
