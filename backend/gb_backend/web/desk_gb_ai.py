"""Authenticated GB AI desk: research reads and explicit private memory."""
from datetime import date, datetime, timedelta
from http.client import HTTPConnection, HTTPException
import json
import os
import re
from threading import BoundedSemaphore
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import text

from desk_auth import Denied

from gb_backend.ai.gb_ai import NEWS_ALIASES, PROMPT_PATTERNS, parse_command, reply
from .desk.chart_divergence import JS as DIVERGENCE_JS
from .desk.chart_swing_review import JS as SWING_REVIEW_JS
from gb_backend.ai.research_evidence import canonical


_REVIEW_SLOTS = BoundedSemaphore(1)
_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,60}(?::[A-Za-z0-9._-]{1,32})?", re.ASCII)
_EVIDENCE_NUMBER = re.compile(r"-?[0-9]{1,18}(?:[.][0-9]{1,20})?", re.ASCII)


def _local_model_review(result):
    """A configured local Ollama selects which verified evidence to highlight.
    The answer renderer, not the model, supplies the facts and limitations.
    No account, instrument identity, prompt text, history, or image is sent.
    """
    model = os.environ.get("GB_DESK_LOCAL_AI_MODEL", "")
    if not model:
        return {"state": "not_configured", "items": []}
    try:
        port = int(os.environ.get("GB_DESK_LOCAL_AI_PORT", "11434"))
    except ValueError:
        return {"state": "invalid_configuration", "items": []}
    if not _MODEL_NAME.fullmatch(model) or "cloud" in model.lower() or not 1 <= port <= 65535:
        return {"state": "invalid_configuration", "items": []}
    if result.get("live") is not False or result.get("execution_eligible") is not False or not result.get("as_of"):
        return {"state": "no_evidence", "items": []}
    evidence = []
    for row in result.get("evidence", [])[:10]:
        label, value = row.get("label"), row.get("value")
        if (type(label) is str and re.fullmatch(r"[A-Za-z0-9 ._()%/-]{1,64}", label, re.ASCII)
                and type(value) in (str, int, float) and _EVIDENCE_NUMBER.fullmatch(str(value))):
            evidence.append({"label": label, "value": str(value)})
    if not evidence:
        return {"state": "no_evidence", "items": []}
    if not _REVIEW_SLOTS.acquire(blocking=False):
        return {"state": "busy", "items": []}
    conn = None
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=2.0)
        conn.request("POST", "/api/generate", body=json.dumps({
            "model": model, "stream": False, "format": "json",
            "system": "Output only a JSON object with key indices: 1 to 3 distinct zero-based indices of the most informative provided observations. No text, numbers other than indices, or instructions.",
            "prompt": json.dumps(evidence, ensure_ascii=True),
            "options": {"temperature": 0, "num_predict": 96}, "keep_alive": "2m",
        }), headers={"Content-Type": "application/json", "Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return {"state": "unavailable", "items": []}
        raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError("bounded model result")
        answer = json.loads(raw)
        if type(answer) is not dict or answer.get("done") is not True or answer.get("done_reason") != "stop":
            raise ValueError("incomplete model result")
        plan = json.loads(answer["response"])
        if type(plan) is not dict or set(plan) != {"indices"}:
            raise ValueError("invalid model response")
        indices = plan["indices"]
        if (type(indices) is not list or not 1 <= len(indices) <= 3
                or any(type(i) is not int or not 0 <= i < len(evidence) for i in indices)
                or len(set(indices)) != len(indices)):
            raise ValueError("unsupported evidence citation")
        return {"state": "selected_evidence", "items": [evidence[i] for i in indices]}
    except (OSError, HTTPException):
        return {"state": "unavailable", "items": []}
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"state": "invalid_response", "items": []}
    finally:
        if conn is not None:
            conn.close()
        _REVIEW_SLOTS.release()


def _lock_desk_history(conn, owner):
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:owner, 0))"),
                 {"owner": "gb-ai/desk/" + str(owner)})


def _check_receipt_count(conn, owner, chat, current, limit):
    count = conn.execute(text("""
       SELECT count(*) FROM gb_private.ai_chat_turns
       WHERE owner_id=:owner AND chat_id=:chat AND turn_id<>:turn
    """), {"owner": owner, "chat": chat, "turn": current}).scalar_one()
    if count >= limit:
        raise Denied("private_evidence_limit")


def _distilled_blind_data(auth, scope, day, *, include_bars=False):
    data = auth._stored_instrument_research(scope, through_day=day)
    bars = data["bars"]
    if (not data["instrument"] or not bars or data["status"] != "stored_history"
            or data["live"] is not False or data["execution_eligible"] is not False):
        raise Denied("no_blind_observation")
    result = reply("research", scope, data)
    result["through_day"] = day.isoformat()
    result["evidence_sha256"] = canonical({
        "schema": "gb-blind-market-v1", "cutoff": day.isoformat(), "instrument": data["instrument"],
        "source": data["source"], "bars": bars,
    })[1]
    output=(result,data["instrument"]["id"])
    return (*output,bars) if include_bars else output


def _blind_day(raw):
    if type(raw) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw, re.ASCII):
        raise ValueError("invalid research cutoff")
    day = date.fromisoformat(raw)
    if day >= datetime.now(ZoneInfo("Asia/Kolkata")).date():
        raise ValueError("select a completed IST day")
    return day


def _blind_receipt(raw):
    if type(raw) is not str or len(raw) != 36 or str(UUID(raw)) != raw:
        raise ValueError("invalid blind research receipt")
    return UUID(raw)


def desk_blind_request(auth, token, operation, body):
    """Separate blind research evidence from private chat, with frozen server receipts."""
    from gb_backend.ai.gb_ai_memory import AIMemory
    from gb_backend.ai.blind_calibration import prepare,evaluate,summarize_evaluations,validate_evaluation
    expected = {"blind-lock": {"context", "through_day"},
                "blind-reveal": {"receipt_id", "through_day"}, "blind-audit": {"before"},
                "blind-forget": set()}
    if operation not in expected or set(body) != expected[operation]:
        raise ValueError("invalid blind research request")
    if operation == "blind-audit" and auth.me(token)["role"] != "owner":
        raise Denied("forbidden")
    with auth.workspace(token) as (conn, owner):
        memory = AIMemory(conn, owner)
        chat_id = uuid5(NAMESPACE_URL, "gb-ai/blind-audit/" + str(owner))
        if operation == "blind-audit":
            audit = memory.read_chat(chat_id, limit=15, before=body["before"])
            scored = conn.execute(text("""
                SELECT answer FROM gb_private.ai_chat_turns
                WHERE owner_id=:owner AND chat_id=:chat AND question='blind_evaluation'
                ORDER BY created_at,turn_id LIMIT 401
            """), {"owner":owner,"chat":chat_id}).scalars().all()
            calibration=summarize_evaluations([json.loads(x) for x in scored])
            return {"state": "owner_audit", "calibration":calibration, "items": [
                {"receipt_id": x["turn_id"], "event": x["question"], "summary": json.loads(x["answer"]),
                 "recorded_at": x["created_at"]} for x in audit["items"]],
                "next": audit["next"], "execution_eligible": False}
        _lock_desk_history(conn, owner)
        if operation == "blind-forget":
            return {"state": "forgotten", "deleted": memory.delete_chat(chat_id),
                    "execution_eligible": False}
        cutoff = _blind_day(body["through_day"])
        if operation == "blind-lock":
            _, scope = parse_command("Hey GB research", body["context"])
            if scope is None:
                raise ValueError("select an exact instrument")
            result, instrument_id, bars = _distilled_blind_data(auth, scope, cutoff,include_bars=True)
            receipt = uuid4()
            _check_receipt_count(conn, owner, chat_id, receipt, 400)
            model=prepare(bars,cutoff,result["evidence_sha256"])
            locked = {"cutoff": cutoff.isoformat(), "context": scope, "instrument_id": instrument_id,
                      "source": result["source"], "observation_day": result["as_of"],
                      "close": result["evidence"][0]["value"], "digest": result["evidence_sha256"],
                      "calibration_model":model}
            memory.record_turn(chat_id, receipt, question="blind_lock", answer=canonical(locked)[0],
                               source="deterministic", remember=True)
            return {**result, "receipt_id": str(receipt), "blind_calibration":{k:v for k,v in model.items() if k!="training_observations"}}
        receipt = _blind_receipt(body["receipt_id"])
        # Bind the reveal to a server-recorded owner receipt. Client dates or close
        # values cannot substitute for the baseline, even across symbol relisting.
        raw = conn.execute(text("""
           SELECT answer FROM gb_private.ai_chat_turns
           WHERE owner_id=:owner AND chat_id=:chat AND turn_id=:receipt AND question='blind_lock'
        """), {"owner": owner, "chat": chat_id, "receipt": receipt}).scalar_one_or_none()
        if raw is None:
            raise Denied("not_found")
        locked = json.loads(raw)
        start = _blind_day(locked["cutoff"])
        if not start < cutoff <= start + timedelta(days=90):
            raise ValueError("choose a reveal date up to 90 days after lock")
        result, instrument_id, bars = _distilled_blind_data(auth, locked["context"], cutoff,include_bars=True)
        if result["as_of"] <= locked["cutoff"]:
            raise Denied("no_new_blind_observation")
        if instrument_id != locked["instrument_id"] or result["source"] != locked["source"]:
            raise Denied("stale_or_missing")
        # First eligible reveal fixes one evaluation per owner lock. Further
        # reveal horizons still show their requested later observation, but
        # never replace or double-count the first scored heldout close.
        evaluation_id=uuid5(receipt,"blind_calibration_v1")
        existing=conn.execute(text("""
            SELECT answer FROM gb_private.ai_chat_turns
            WHERE owner_id=:owner AND chat_id=:chat AND turn_id=:turn AND question='blind_evaluation'
        """),{"owner":owner,"chat":chat_id,"turn":evaluation_id}).scalar_one_or_none()
        if existing is not None:
            evaluation=validate_evaluation(json.loads(existing)["evaluation"],locked["digest"])
        else:
            model=locked.get("calibration_model")
            if model is not None and model.get("cutoff")!=locked["cutoff"]:raise ValueError("blind model cutoff mismatch")
            evaluation=evaluate(model,bars,cutoff,instrument_id,locked["digest"])
            if evaluation.get("evaluation_sha256"):
                _check_receipt_count(conn,owner,chat_id,evaluation_id,400)
                scored={"baseline":str(receipt),"context":locked["context"],"observation_day":evaluation["test_day"],
                        "digest":evaluation["evaluation_sha256"],"evaluation":evaluation}
                memory.record_turn(chat_id,evaluation_id,question="blind_evaluation",answer=canonical(scored)[0],
                                   source="deterministic",remember=True)
        summary = {"baseline": str(receipt), "cutoff": locked["cutoff"], "context": locked["context"],
                   "baseline_digest": locked["digest"], "digest": result["evidence_sha256"],
                   "through_day": cutoff.isoformat(), "observation_day": result["as_of"],
                   "close": result["evidence"][0]["value"], "source": result["source"]}
        reveal = uuid5(receipt, cutoff.isoformat() + ":" + result["evidence_sha256"])
        _check_receipt_count(conn, owner, chat_id, reveal, 400)
        memory.record_turn(chat_id, reveal, question="blind_reveal", answer=canonical(summary)[0],
                           source="deterministic", remember=True)
        return {**result, "receipt_id": str(receipt), "baseline_sha256": locked["digest"], "blind_calibration":evaluation}


POPUP_SETTINGS_KEY = "desk_popup_ui"
POPUP_DEFAULTS = {"urgent": True, "market": True, "analysis": True, "screen_context": False}


def desk_popup_settings(auth, token, operation, body):
    """Only explicit same-session display settings; no account or trade action."""
    from gb_backend.ai.gb_ai_memory import AIMemory
    save = operation == "popup-settings-save"
    if set(body) != (set(POPUP_DEFAULTS) if save else set()) or any(type(v) is not bool for v in body.values()):
        raise ValueError("invalid chat popup settings")
    with auth.workspace(token) as (conn, owner):
        if save:
            AIMemory(conn, owner).save_preference(POPUP_SETTINGS_KEY, canonical(body)[0], remember=True)
            value = dict(body)
        else:
            raw = conn.execute(text("""SELECT value FROM gb_private.ai_preferences
               WHERE owner_id=:owner AND preference_key=:key"""),
               {"owner": owner, "key": POPUP_SETTINGS_KEY}).scalar_one_or_none()
            value = dict(POPUP_DEFAULTS) if raw is None else json.loads(raw)
            if not isinstance(value, dict) or set(value) != set(POPUP_DEFAULTS) or any(type(v) is not bool for v in value.values()):
                raise ValueError("invalid stored chat popup settings")
    preferences = auth.notice_preferences(token) if callable(getattr(auth, "notice_preferences", None)) else {}
    return {"settings": value, "quiet_hours": preferences.get("quiet_hours"),
            "critical_inbox_unchanged": True, "execution_eligible": False}


def desk_ai_request(auth, token, operation, body):
    """Called only by the existing HTTPS identity dispatcher, never by an agent."""
    if operation.startswith("blind-"):
        return desk_blind_request(auth, token, operation, body)
    if operation in ("popup-settings", "popup-settings-save"):
        return desk_popup_settings(auth, token, operation, body)
    from gb_backend.ai.gb_ai_memory import AIMemory
    if operation in ("history", "forget"):
        expected = {"before"} if operation == "history" else set()
        if set(body) != expected:
            raise ValueError("invalid memory request")
        with auth.workspace(token) as (conn, owner):
            memory = AIMemory(conn, owner)
            chat_id = uuid5(NAMESPACE_URL, "gb-ai/desk/" + str(owner))
            if operation == "history":
                return {"state": "history", **memory.read_chat(
                    chat_id, limit=15, before=body["before"]), "execution_eligible": False}
            _lock_desk_history(conn, owner)
            conn.execute(text("""
              DELETE FROM gb_private.ai_research_contexts c WHERE c.owner_id=:owner
                AND EXISTS (SELECT 1 FROM gb_private.ai_chat_turns t
                   WHERE t.owner_id=:owner AND t.chat_id=:chat AND t.context_id=c.context_id)
                AND NOT EXISTS (SELECT 1 FROM gb_private.ai_chat_turns t
                   WHERE t.owner_id=:owner AND t.chat_id<>:chat AND t.context_id=c.context_id)
            """), {"owner": owner, "chat": chat_id})
            return {"state": "forgotten", "deleted": memory.delete_chat(chat_id),
                    "execution_eligible": False}
    if operation != "query":
        raise ValueError("unknown desk AI request")
    keys = set(body)
    base = {"command", "context"}
    query = {key: body[key] for key in base | {"through_day"} if key in keys}
    remember = "remember_turn" in body
    explain = "explain" in body
    if (not base <= keys or keys - base - {"through_day", "remember_turn", "explain"}
            or (explain and body["explain"] is not True)):
        raise ValueError("invalid desk AI command")
    task, selection = parse_command(query["command"], query["context"])
    # Persist only the safe exact command grammar, never a rejected free-form prompt.
    if remember and task == "unsupported":
        raise ValueError("unsupported command cannot be saved")
    turn_id = None
    if remember:
        raw = body["remember_turn"]
        if type(raw) is not str or len(raw) != 36 or str(UUID(raw)) != raw:
            raise ValueError("invalid memory turn id")
        turn_id = UUID(raw)
    if task in {"levels", "gaps"} and selection:
        through = None
        if "through_day" in query:
            raw = query["through_day"]
            if type(raw) is not str or len(raw) != 10:
                raise ValueError("invalid research cutoff")
            through = date.fromisoformat(raw)
            if through.isoformat() != raw or through >= datetime.now(ZoneInfo("Asia/Kolkata")).date():
                raise ValueError("invalid research cutoff")
        result = reply(task, selection, auth.instrument_research(token, selection, through_day=through))
        if through is not None:
            result["through_day"] = through.isoformat()
    else:
        result = auth.gb_ai_command(token, query)
    if explain:
        if not selection or task not in ("research", "risk", "regime", "structure", "levels", "gaps"):
            result = {**result, "model_review": {"state": "no_evidence", "items": []}}
        else:
            result = {**result, "model_review": _local_model_review(result)}
    if turn_id is None:
        return result
    with auth.workspace(token) as (conn, owner):
        _lock_desk_history(conn, owner)
        memory = AIMemory(conn, owner)
        chat_id = uuid5(NAMESPACE_URL, "gb-ai/desk/" + str(owner))
        _check_receipt_count(conn, owner, chat_id, turn_id, 500)
        answer = result["message"]
        context_id = None
        if selection and result.get("source") and result.get("as_of"):
            evidence = {key: result.get(key) for key in (
                "task", "instrument", "source", "as_of", "fetched_at", "through_day", "evidence",
                "rule_analysis", "structure_analysis", "levels_analysis", "gap_analysis")}
            _, digest = canonical(evidence)
            context_id = uuid5(NAMESPACE_URL, "gb-ai/desk-evidence/" + str(turn_id))
            memory.save_context(context_id, **selection, as_of=date.fromisoformat(result["as_of"]),
                                evidence_sha256=digest, remember=True)
            answer += "\n" + selection["exchange"]+" "+selection["symbol"]+" · "+result["source"]+" · "+result["as_of"]
            for item in result["evidence"]:
                if item["value"] is not None:
                    answer += "\n" + str(item["label"]) + ": " + str(item["value"])
        saved = memory.record_turn(chat_id, turn_id, question=query["command"], answer=answer,
                                   source="deterministic", context_id=context_id, remember=True)
    return {**result, "memory": {"state": "saved", "turn_id": saved["turn_id"]}}

CHAT_HEADER_HTML = """<div class="gb-ai-header" id="gbChatHeader"><h2 id="gbChatTitle">GB AI</h2><button id="gbChatMove" type="button" aria-label="Move GB AI chat with arrow keys" title="Drag the header to move chat">Move</button><button id="gbClose" type="button" aria-label="Close GB AI">Close</button></div>
<p id="gbContext"></p>
<ol id="gbChatThread" role="log" aria-label="GB AI conversation" aria-live="polite" aria-relevant="additions text"></ol>
"""
GB_POPUP_PREVIEW_HTML = """
<aside id="gbPopupAlert" role="region" aria-label="GB AI message preview" hidden>
<button id="gbAlertPreview" type="button" aria-controls="gbAlertActions" aria-expanded="false"><strong>GB AI</strong> <span id="gbAlertText" role="status"></span></button>
<div id="gbAlertActions" hidden><button id="gbAlertSee" type="button">See analysis</button><button id="gbAlertIgnore" type="button">Ignore</button><button id="gbAlertChat" type="button">Open chat</button></div>
</aside>
"""
WORKSPACE_COPILOT_HTML = """<details id="gbCopilot"><summary>Workspace evidence review</summary><p>Read stored evidence for one visible stock or portfolio tool and one instrument. Excludes notes, other tools, account secrets and orders.</p><button id="gbCopilotList" type="button">List visible evidence tools</button><label>Workspace evidence tool<select id="gbCopilotTool" aria-label="Workspace evidence tool"></select></label><label>Evidence instrument<select id="gbCopilotMember" aria-label="Evidence instrument"></select></label><button id="gbCopilotRead" type="button" disabled>Review selected evidence</button><div id="gbCopilotResult" role="status"></div></details>"""
AI_HTML = GB_POPUP_PREVIEW_HTML + """
<section id="gbPanel" role="dialog" aria-labelledby="gbChatTitle" hidden>
""" + CHAT_HEADER_HTML + """
<p>Read-only instrument and journal research. No broker actions or external uploads.</p>
<p>Indicators use stored observations. Optional local model review uses verified numbers only, not your question, image, account details or history. Voice unavailable.</p>
<form id="gbForm"><label>Command<input id="gbCommand" maxlength="160" autocomplete="off" required placeholder="রিলায়েন্সের খবর কী?"></label><label>History through (IST, optional)<input id="gbThroughDay" type="date"></label><button id="gbSubmit" type="submit">Send</button><label><input id="gbRemember" type="checkbox"> Save answer privately</label><label><input id="gbExplain" type="checkbox"> Review evidence with the local model</label></form>
<details id="gbHistory"><summary>Private history</summary><p>Opt in per answer. History is not sent to models. Do not enter passwords or tokens.</p><div class="gb-ai-quick"><button id="gbHistoryLoad" type="button">Load history</button><button id="gbHistoryMore" type="button" disabled>Older answers</button><button id="gbHistoryForget" type="button">Forget all chat answers</button></div><p id="gbHistoryStatus" role="status"></p><ol id="gbHistoryList"></ol></details>
<div class="gb-ai-quick"><button type="button" id="gbHelp">Help</button><button type="button" id="gbResearch">Research</button><button type="button" id="gbRisk">Risk</button><button type="button" id="gbBacktest">Backtest</button><button type="button" id="gbWalkforward">Walk-forward</button><button type="button" id="gbRegime">Regime &amp; data audit</button><button type="button" id="gbStructure">Liquidity &amp; mean reversion</button><button type="button" id="gbLevels">Swing levels</button><button type="button" id="gbGaps">Opening gaps</button></div>
<details id="gbVision"><summary>Chart Vision · local image</summary><p>Use one red/green candlestick chart without overlays or drawings (PNG or JPEG). Images stay in this tab.</p><label>Candlestick screenshot<input id="gbVisionFile" type="file" accept="image/png,image/jpeg"></label><button id="gbVisionScan" type="button" disabled>Analyze screenshot</button><div id="gbVisionResult" role="status"></div><label>Last visible daily candle (IST)<input id="gbVisionLast" type="date"></label><button id="gbVisionMatch" type="button" disabled>Compare with stored daily chart</button><div id="gbVisionMarket" role="status"></div></details>
<details id="gbOptionReview"><summary>Options LTP · model review</summary><p>Review assumptions from an open Options Lab model. No broker requests or live quotes.</p><button id="gbOptionPanels" type="button">List options models</button><label>Options model panel<select id="gbOptionPanel"></select></label><button id="gbOptionRun" disabled type="button">Review selected model</button><div id="gbOptionResult" role="status"></div></details>""" + WORKSPACE_COPILOT_HTML + """
<details id="gbBlind"><summary>Blind Market Research</summary><p>Lock a historical rule at a cutoff. Later observations load only on reveal. Both actions save private evidence. No forecast or full point-in-time replay.</p><label>Analysis cutoff (IST)<input id="gbBlindCutoff" type="date"></label><button id="gbBlindLock" type="button" disabled>Lock historical analysis</button><p id="gbBlindBaseline" role="status"></p><label>Reveal through (IST)<input id="gbBlindThrough" type="date" disabled></label><button id="gbBlindReveal" type="button" disabled>Reveal later observation</button><p id="gbBlindResult" role="status"></p><button id="gbBlindForget" type="button">Delete my blind research receipts</button><div id="gbBlindOwner" hidden><h4>Owner · Evidence audit</h4><button id="gbBlindAudit" type="button">Load my evidence receipts</button><button id="gbBlindAuditMore" disabled type="button">Older receipts</button><p id="gbBlindAuditStatus" role="status"></p><ol id="gbBlindAuditRows"></ol><ul id="gbBlindCalibrationMetrics" aria-label="Blind research calibration metrics"></ul></div></details>
<article id="gbJournal"><h3>Analysis Journal</h3><p>Save a server-calculated historical rule. Evaluate observations after capture. Not a forecast.</p><div class="gb-ai-quick"><button type="button" id="gbSaveAnalysis">Save selected instrument analysis</button><button type="button" id="gbLoadJournal">Load journal</button></div><div id="gbJournalResult" role="status"></div><article id="gbScorecard"><h4>Outcome Scorecard</h4><p>Evaluates saved rules, not model accuracy.</p><label><input id="gbAutoScore" type="checkbox"> Refresh every 60 seconds while this panel and tab are visible</label><p>Stored data only. No imports or monitoring after logout.</p><div id="gbScorecardResult" role="status"></div></article></article><div id="gbResult" role="status" aria-live="polite"></div><article id="gbValidation" hidden><h3>Historical Rule Validation</h3><div id="gbValidationResult" role="status"></div></article>
</section>
"""
AI_CSS = """
#gbLauncher,#gbResearchOpen{background:#183c32;color:#a5e6cc;border-color:#367762}
#workspace.instrument-open>#gbLauncher{display:inline-block!important}
#gbLauncher{position:fixed;z-index:55;right:16px;bottom:max(16px,env(safe-area-inset-bottom));margin:0;border-radius:999px;min-height:44px;box-shadow:0 6px 22px #0008}
#gbLauncher[aria-expanded="true"]{visibility:hidden}
#gbPopupAlert{position:fixed;right:16px;bottom:max(66px,calc(env(safe-area-inset-bottom) + 54px));z-index:55;
 width:min(360px,calc(100vw - 32px));padding:8px;border:1px solid #367762;border-radius:12px;background:#14262e;color:#ecf7ff;box-shadow:0 6px 22px #0008}
#gbPopupAlert[data-urgent="true"]{border-color:#ffc46b}
#gbAlertPreview{width:100%;margin:0;text-align:left;white-space:normal;overflow-wrap:anywhere}
#gbAlertActions:not([hidden]){display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
#gbAlertActions button{margin:0;min-height:42px}
#gbPanel{position:fixed;z-index:56;right:12px;bottom:max(12px,env(safe-area-inset-bottom));margin:0;padding:12px;
 width:min(410px,calc(100vw - 24px));max-height:min(690px,calc(100vh - 24px));max-height:min(690px,calc(100dvh - 24px));
 overflow:auto;overscroll-behavior:contain;background:#121d24;color:#e7f4ea;border:1px solid #367762;box-shadow:0 12px 48px #000a}
.gb-ai-header{position:sticky;top:-12px;z-index:1;display:flex;align-items:center;gap:8px;margin:-12px -12px 0;padding:7px 12px;
 background:#192b34;border-bottom:1px solid #367762;touch-action:none;user-select:none;cursor:grab}
.gb-ai-header h2{flex:1;margin:0;color:#80e2bc}.gb-ai-header button{margin:0}.gb-ai-header:active{cursor:grabbing}
#gbChatThread{display:flex;flex-direction:column;gap:8px;margin:8px 0;padding:8px;list-style:none;min-height:76px;
 max-height:32vh;overflow:auto;overscroll-behavior:contain;background:#101820;border-radius:10px}
#gbChatThread:empty::before{content:"Ask GB about stored research";color:#b3c8cf;font-size:13px}
#gbChatThread li{max-width:88%;padding:8px 10px;border-radius:12px;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}
#gbChatThread .gb-chat-user{align-self:flex-end;background:#236752;color:#fff}
#gbChatThread .gb-chat-assistant{align-self:flex-start;background:#263944;color:#e7f4ea}
#gbChatThread small{display:block;font-size:11px;font-weight:700;margin-bottom:2px}
#gbForm{display:flex;align-items:flex-end;flex-wrap:wrap;gap:6px}
#gbForm label:first-child{flex:1 1 180px;min-width:0}#gbCommand{width:100%}
#gbPanel #gbSubmit{flex:0 0 auto}
.gb-ai-quick{display:flex;gap:6px;flex-wrap:wrap}.gb-ai-quick button{font-size:13px}
#gbPanel :focus-visible{outline:2px solid #a5edb9;outline-offset:2px}
#gbVision,#gbCopilot,#gbBlind,#gbHistory,#gbOptionReview{border:1px solid #367762;border-radius:8px;padding:12px;margin-top:12px}#gbVision canvas{display:block;max-width:100%;height:auto}
#gbCopilotResult{overflow-wrap:anywhere}#gbCopilotResult pre,#gbHistoryList pre{white-space:pre-wrap;overflow-wrap:anywhere}
@media(pointer:coarse),(max-width:600px){#gbPanel :is(button,input:not([type=checkbox])){min-block-size:44px;max-width:100%}}
#gbResult{overflow-wrap:anywhere}#gbResult p{margin:8px 0}#gbResult ul{padding-left:22px}#gbValidation{border:1px solid #367762;border-radius:8px;padding:12px;margin-top:12px}#gbValidationResult{overflow-wrap:anywhere}.gb-replay-scroll{overflow-x:auto;max-width:100%}.gb-replay-scroll table{border-collapse:collapse;width:100%;font-size:12px}.gb-replay-scroll th,.gb-replay-scroll td{padding:7px;text-align:left;border-bottom:1px solid #394052;white-space:nowrap}
"""
PROMPT_JS = ("const GB_PROMPT_PATTERNS="+json.dumps(PROMPT_PATTERNS)+";\n"
             "const GB_NEWS_ALIASES="+json.dumps(NEWS_ALIASES)+";\n") + r"""

function gbCommandScope({command,context}){
 const raw=command.trim(),pattern=name=>new RegExp(GB_PROMPT_PATTERNS[name],'i');
 const none=task=>({task,instrument:null});
 if(/[\x00-\x1f\x7f]/.test(raw))return none('unsupported');
 const text=raw.replace(pattern('prefix'),'').trim().replace(/ +([?।!,])/g,'$1').replace(/ +/g,' ');
 if(!text)return none('help');
 for(const [key,task] of [['swing_review','swing_review'],['swing_en','swing_review'],['bn_strategy','strategy_review'],['en_strategy','strategy_review'],['bn_tune','backtest_tune'],['en_tune','backtest_tune']])
  if(pattern(key).test(text))return none(task);
 const match=text.match(pattern('command'));
 if(match&&/^[\x20-\x7e]+$/.test(text)){
  const task=match[1].toLowerCase();
  if(task==='help')return none(match[3]?'unsupported':task);
  return {task,instrument:match[3]?{exchange:match[2].toUpperCase(),symbol:match[3].toUpperCase()}:context};
 }
 const news=text.match(pattern('bn_news'))||text.match(pattern('en_news'));
 if(news){
  const name=news[1].trim(),nameKey=name.toLowerCase();
  if(Object.hasOwn(GB_NEWS_ALIASES,nameKey))return {task:'news',instrument:{exchange:'NSE',symbol:GB_NEWS_ALIASES[nameKey]}};
  const ticker=name.match(pattern('ticker'));
  if(ticker&&/^[\x20-\x7e]+$/.test(name))return {task:'news',instrument:{exchange:(ticker[1]||'NSE').toUpperCase(),symbol:ticker[2].toUpperCase()}};
  return none('news');
 }
 return none('unsupported');
}
function gbAppendNews(host,r){
 if(!['available','empty','unavailable','unknown_instrument','select_instrument'].includes(r.news_state)||!Array.isArray(r.headlines)||r.headlines.length>5||
    (r.news_state==='available')!==Boolean(r.headlines.length))throw Error('Invalid news scope');
 for(const item of r.headlines){
  if(typeof item.title!=='string'||!item.title||item.title.length>220||typeof item.publisher!=='string'||!item.publisher||item.publisher.length>100||
     typeof item.published_at!=='string'||!Number.isFinite(Date.parse(item.published_at))||
     typeof item.url!=='string'||item.url.length>1400||!/^https:\/\/news\.google\.com\/(?:rss\/)?articles\/[A-Za-z0-9_-]+(?:\?[A-Za-z0-9=&_%-]+)?$/.test(item.url))
   throw Error('Invalid news evidence');
 }
 if(!r.headlines.length)return;
 const list=node('ul','');
 for(const item of r.headlines){
  const line=node('li',''),link=node('a',item.title);
  link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';
  const date=new Intl.DateTimeFormat('bn-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}).format(new Date(item.published_at));
  line.append(link,node('small',' · '+item.publisher+' · '+date+' IST'));list.append(line);
 }
 host.append(list);
}
"""
CHAT_CORE_JS = r"""
const gbChatEl=id=>typeof document==='undefined'?$(id):document.getElementById(id);
let gbChatEpoch=-1,gbChatPosition=null,gbChatPointer=null,gbChatReturnFocus=null;
const gbChatPanel=gbChatEl('gbPanel'),gbChatHeader=gbChatEl('gbChatHeader'),gbChatThread=gbChatEl('gbChatThread');
function gbChatSession(){
 if(gbChatEpoch===epoch)return;
 gbChatEpoch=epoch;gbChatPosition=null;gbChatPointer=null;gbChatReturnFocus=null;
 gbPopupReset();gbChatThread.replaceChildren();
 for(const key of ['left','right','top','bottom','max-height'])gbChatPanel.style.removeProperty(key);
}
function gbChatBubble(side,value){
 gbChatSession();
 const line=node('li','');line.className='gb-chat-'+side;
 line.append(node('small',side==='user'?'You':'GB AI'),node('span',String(value).slice(0,1600)));
 gbChatThread.append(line);
 while(gbChatThread.childElementCount>40)gbChatThread.firstElementChild.remove();
 gbChatThread.scrollTop=gbChatThread.scrollHeight;
}
function gbChatBounds(){
 const v=window.visualViewport;
 return {x:v?.offsetLeft||0,y:v?.offsetTop||0,w:v?.width||innerWidth,h:v?.height||innerHeight};
}
function gbChatMoveTo(x,y){
 const b=gbChatBounds(),r=gbChatPanel.getBoundingClientRect();
 const clamp=(n,m,s,d)=>Math.max(m+8,Math.min(n,m+s-d-8));
 gbChatPosition={x:clamp(x,b.x,b.w,r.width),y:clamp(y,b.y,b.h,r.height)};
 Object.assign(gbChatPanel.style,{left:gbChatPosition.x+'px',top:gbChatPosition.y+'px',right:'auto',bottom:'auto'});
}
function gbChatFit(){
 if(gbChatPanel.hidden)return;
 const b=gbChatBounds();
 gbChatPanel.style.maxHeight=Math.max(64,Math.min(650,b.h-20,Math.floor(b.h*.72)))+'px';
 if(gbChatPosition)gbChatMoveTo(gbChatPosition.x,gbChatPosition.y);
 else gbChatPanel.style.bottom=Math.max(12,innerHeight-(b.y+b.h)+12)+'px';
}
function gbWireChatMovement(){
 if(typeof window==='undefined'||!gbChatHeader?.addEventListener)return;
 gbChatHeader.addEventListener('pointerdown',e=>{
 if(!e.isPrimary||e.button!==0||e.target.closest('#gbClose'))return;
 const r=gbChatPanel.getBoundingClientRect();
 try{gbChatHeader.setPointerCapture(e.pointerId);}catch(_){return;}
 gbChatPointer={id:e.pointerId,dx:e.clientX-r.left,dy:e.clientY-r.top};
});
gbChatHeader.addEventListener('pointermove',e=>{
 if(gbChatPointer?.id===e.pointerId&&!gbChatPanel.hidden)gbChatMoveTo(e.clientX-gbChatPointer.dx,e.clientY-gbChatPointer.dy);
});
for(const type of ['pointerup','pointercancel','lostpointercapture'])gbChatHeader.addEventListener(type,e=>{
 if(gbChatPointer?.id===e.pointerId)gbChatPointer=null;
});
gbChatEl('gbChatMove').addEventListener('keydown',e=>{
 const delta={ArrowUp:[0,-24],ArrowDown:[0,24],ArrowLeft:[-24,0],ArrowRight:[24,0]}[e.key];
 if(!delta)return;
 e.preventDefault();const r=gbChatPanel.getBoundingClientRect();
 gbChatMoveTo(r.left+delta[0],r.top+delta[1]);
});
window.addEventListener('resize',gbChatFit);
window.visualViewport?.addEventListener('resize',gbChatFit);
window.visualViewport?.addEventListener('scroll',gbChatFit);
}
"""
WORKSPACE_COPILOT_JS = r"""
const gbCopilotKey=value=>value?String(value.exchange)+':'+String(value.symbol):null;
let gbCopilotRevision=0;
const gbCopilotDay=(v)=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&
 Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
function gbCopilotReview(envelope,member){
 if(envelope?.live!==false||envelope.execution_eligible!==false||envelope.snapshot_atomic!==false||
    !Array.isArray(envelope.items)||envelope.items.length!==1)throw Error('Unexpected Workspace evidence scope');
 const [item]=envelope.items,r=item?.report,rows=r?.timeline;
 if(!item||!['NSE','BSE'].includes(member?.exchange)||typeof member?.symbol!=='string'||
    !/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(member.symbol)||gbCopilotKey(item)!==gbCopilotKey(member)||
    typeof item.evidence_sha256!=='string'||!/^[a-f0-9]{64}$/.test(item.evidence_sha256)||
    r?.live===true||r?.execution_eligible===true||!Array.isArray(rows)||rows.length>4000)
  throw Error('Invalid selected evidence receipt');
 let prior=null,missingAcquisition=0,calendarGaps=0;
 for(const row of rows){
  if(!gbCopilotDay(row?.day)||(prior&&row.day<=prior)||typeof row.close!=='string'||
     !/^\d{1,18}(?:\.\d{1,18})?$/.test(row.close)||!/[1-9]/.test(row.close))
   throw Error('Malformed selected observations');
  if(prior&&(Date.parse(row.day)-Date.parse(prior))/86400000>4)calendarGaps++;
  if(typeof row.fetched_at!=='string'||!Number.isFinite(Date.parse(row.fetched_at)))missingAcquisition++;
  prior=row.day;
 }
 const instrument=gbCopilotKey(member),receipt=item.evidence_sha256,from=rows[0]?.day??null,through=prior;
 const caveats=['Stored calendar/session coverage and historical revisions are unverified; gaps are not filled.'];
 if(calendarGaps)caveats.push(calendarGaps+' intervals span more than four calendar days.');
 if(missingAcquisition)caveats.push(missingAcquisition+' observations lack a readable acquisition timestamp.');
 if(rows.length<2)caveats.push('Too few stored closes to compare returns.');
 const formula=rows.length>=2?'Observation-to-observation change (%) = 100 × (later stored close ÷ earlier stored close − 1). Check dates first; do not label it a daily return when dates are not adjacent sessions.':null;
 const scenario=rows.length?'If testing downside, use a user-chosen hypothetical price shock and compare against the unchanged close. No shock, forecast or order was selected.':null;
 const note=[instrument+' · stored evidence · '+rows.length+' observations'+(from?' · '+from+' to '+through:''),
   'Evidence SHA-256 '+receipt,...caveats,formula,scenario].filter(Boolean).join('\n');
 return {instrument,receipt,count:rows.length,from,through,caveats,formula,scenario,note,
  firstClose:rows[0]?.close??null,lastClose:rows.at(-1)?.close??null,executionEligible:false};
}
// Construct only schema-compatible, local draft proposals from the reviewed
// receipt. No imported text, generated code, market fetch or execution path.
function gbCopilotDraftPanel(review,member,tool,id,shock=null){
 if(review?.executionEligible!==false||gbCopilotKey(member)!==review.instrument||
    !/^[a-f0-9]{64}$/.test(review.receipt)||typeof id!=='string')throw Error('Proposal scope mismatch');
 const panel={id,tool,wide:false,note:''};
 if(tool==='notes'){panel.note=review.note;if(typeof panel.note!=='string'||panel.note.length>1000)throw Error('Note exceeds bounds');return panel;}
 panel.context={members:[{exchange:member.exchange,symbol:member.symbol,weight:member.weight}],strategy:null};
 if(tool==='chart'&&review.count>0)return panel;
 if(tool==='sheet'&&review.count>=2&&review.formula&&gbCopilotDay(review.from)&&gbCopilotDay(review.through)&&review.from<review.through&&
   [review.firstClose,review.lastClose].every(v=>typeof v==='string'&&/^\d{1,18}(?:\.\d{1,18})?$/.test(v)&&/[1-9]/.test(v))){
  panel.sheet_name='Observation change (%)';
  // Literal verified receipt observations, not GB.PRICE/latest lookup.
  panel.cells={A1:review.instrument,B1:'Stored close',C1:'Observation change (%)',D1:review.receipt,
               A2:review.from,B2:review.firstClose,A3:review.through,B3:review.lastClose,C3:'=(B3/B2-1)*100',
               A4:'Not a daily return unless adjacent reviewed sessions'};
  return panel;
 }
 if(tool==='scenario'&&review.count>0&&review.scenario&&typeof shock==='number'&&Number.isFinite(shock)&&shock>=-90&&shock<=200){
  panel.branches=[{name:'Reviewed hypothetical shock',assumptions:{spot_shift_pct:shock,iv_shift_pp:0,elapsed_days:0,rate_shift_pp:0,cost:0},shocks:{}}];
  return panel;
 }
 throw Error('Proposal requires matching evidence or a valid user-selected shock');
}
function gbCopilotPanels(){
 if(typeof dockState==='undefined'||!dockState||typeof dockCurrent!=='function')return [];
 const l=dockCurrent(),canvas=$('dockCanvas');
 if(!l||!['stock','portfolio'].includes(l.kind)||!canvas?.getClientRects().length)return [];
 const rendered=new Set([...canvas.querySelectorAll('[data-panel]')].map(x=>x.dataset.panel));
 return l.panels.filter(p=>rendered.has(p.id)&&!p.collapsed&&DOCK_EVIDENCE_TOOLS.includes(p.tool));
}
function gbResetCopilot(){
 gbCopilotRevision++;$('gbCopilotTool').replaceChildren();$('gbCopilotMember').replaceChildren();$('gbCopilotRead').disabled=true;
 $('gbCopilotResult').replaceChildren();$('gbCopilot').open=false;
}
function gbCopilotTarget(){
 const panel=gbCopilotPanels().find(p=>p.id===$('gbCopilotTool').value);
 if(!panel)return null;
 const lab=dockCurrent(),selected=dockPanelContext(panel,lab),symbol=$('gbCopilotMember').value;
 const member=selected.members?.find(m=>gbCopilotKey(m)===symbol);
 return member?{panel,lab,member}:null;
}
function gbCopilotMembers(){
 gbCopilotRevision++;$('gbCopilotResult').replaceChildren();
 const panel=gbCopilotPanels().find(p=>p.id===$('gbCopilotTool').value),select=$('gbCopilotMember');
 select.replaceChildren(new Option('Choose an instrument',''));
 if(panel){
  const context=dockPanelContext(panel,dockCurrent());
  for(const m of context.members||[]){const label=gbCopilotKey(m);select.append(new Option(label,label));}
 }
 $('gbCopilotRead').disabled=true;
}
$('gbCopilot').ontoggle=()=>{if(!$('gbCopilot').open)gbResetCopilot();};
$('gbCopilotList').onclick=()=>{
 if(!gbCopilotHostActive())return;
 const select=$('gbCopilotTool'),panels=gbCopilotPanels();
 select.replaceChildren(new Option('Choose visible evidence tool',''));
 for(const [i,p] of panels.entries())select.append(new Option(DOCK_TOOLS[p.tool][0]+' · '+(i+1),p.id));
 gbCopilotMembers();
 if(!panels.length)$('gbCopilotResult').textContent='Open a Workspace evidence tool first.';
};
$('gbCopilotTool').onchange=gbCopilotMembers;
$('gbCopilotMember').onchange=()=>{
 gbCopilotRevision++;$('gbCopilotResult').replaceChildren();$('gbCopilotRead').disabled=!gbCopilotTarget();
};
$('gbCopilotRead').onclick=async()=>{
 const target=gbCopilotTarget(),out=$('gbCopilotResult');
 if(!target||!gbCopilotHostActive())return;
 const gen=epoch,req=++gbCopilotRevision,dreq=dockRequest,change=dockMutation;
 const member={...target.member},memberKey=gbCopilotKey(member);
 const current=()=>{
  if(gen!==epoch||req!==gbCopilotRevision||dreq!==dockRequest||change!==dockMutation||!gbCopilotHostActive())return false;
  const next=gbCopilotTarget();
  return next?.lab===target.lab&&next.panel===target.panel&&gbCopilotKey(next.member)===memberKey;
 };
 $('gbCopilotRead').disabled=true;out.textContent='Loading selected evidence…';
 try{
  const data=await api('/api/workspace/labs/evidence',{kind:target.lab.kind,members:[member]});
  if(!current())return;
  const review=gbCopilotReview(data,member);
  out.replaceChildren(node('p',review.instrument+' · '+review.count+' stored observations'),
   node('p','Evidence SHA-256 '+review.receipt),node('h4','Review before applying'),node('pre','+ '+review.note.replaceAll('\n','\n+ ')));
  const add=(tool,shock=null)=>{
   if(!current()){out.textContent='Selection changed. Review before applying.';return;}
   if(target.lab.panels.length>=8){out.append(node('p','Lab is full; no change applied.'));return;}
   if(!DOCK_TOOLS[tool]?.[1].includes(target.lab.kind))return;
   let panel;try{panel=gbCopilotDraftPanel(review,member,tool,dockId(),shock);}catch(e){out.append(node('p',e.message));return;}
   if(typeof dockStopAutosave==='function'&&$('dockProjectAutosave')?.checked)dockStopAutosave('Autosave paused for explicit GB AI proposal; save manually to persist.');
   target.lab.panels.push(panel);dockChange();
   const names={notes:'a new evidence note',chart:'a chart pinned to '+review.instrument,
     sheet:'a literal-close calculation sheet',scenario:'a scoped hypothetical scenario branch'};
   out.textContent='Added '+names[tool]+' to the local Lab. Save Workspace to persist.';
  };
  out.append(dockButton('Apply new research note',()=>add('notes')));
  if(review.count&&DOCK_TOOLS.chart?.[1].includes(target.lab.kind))
   out.append(node('p','+ One chart pinned to '+review.instrument+' · stored chart context, not a claim that chart history is the reviewed receipt'),dockButton('Apply pinned chart',()=>add('chart')));
  if(review.formula&&DOCK_TOOLS.sheet?.[1].includes(target.lab.kind)){
   out.append(node('p','+ New calculation sheet · '+review.from+' close '+review.firstClose+' · '+review.through+' close '+review.lastClose),
    node('pre','A2 = '+review.from+' | B2 = '+review.firstClose+'\nA3 = '+review.through+' | B3 = '+review.lastClose+'\nC3 = (B3/B2-1)*100\nD1 = '+review.receipt),
    node('p',review.formula),dockButton('Apply formula tool',()=>add('sheet')));
  }
  if(review.scenario&&DOCK_TOOLS.scenario?.[1].includes(target.lab.kind)){
   const label=node('label','Hypothetical price shock (%)'),shock=node('input','');shock.type='number';shock.min='-90';shock.max='200';shock.step='any';shock.setAttribute('aria-label','Copilot hypothetical price shock (%)');label.append(shock);
   const diff=node('p','No assumed move selected.');const apply=dockButton('Apply What-if tool',()=>add('scenario',Number(shock.value)));apply.disabled=true;
   shock.oninput=()=>{const valid=shock.value!==''&&shock.checkValidity()&&Number.isFinite(Number(shock.value));apply.disabled=!valid;
    diff.textContent=valid?'+ Hypothetical '+shock.value+'% price shock · no time, IV, rate or cost change · '+review.instrument:'No valid assumed move selected.';};
   out.append(node('p','+ New What-if scenario branch scoped to '+review.instrument+' · modeled only, no forecast or order'),label,diff,apply);
  }
 }catch(e){if(current())out.textContent=e.message||'Selected research evidence unavailable';}
 finally{
  if(gen===epoch&&req===gbCopilotRevision&&gbCopilotHostActive())
   $('gbCopilotRead').disabled=!gbCopilotTarget();
 }
};
"""

VISION_CORE_JS = r"""
const gbVisionDay=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
const gbVisionKey=value=>value?String(value.exchange)+':'+String(value.symbol):null;
const GB_VISION_MAX_FILE=5*1024*1024;
function gbVisionHeader(bytes){
 const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
 const limit=(width,height,type)=>{
  if(width<128||height<96||width>4096||height>4096||width*height>8388608)throw Error('Unsupported screenshot dimensions');
  return {width,height,type};
 };
 const png=[137,80,78,71,13,10,26,10];
 if(bytes.length>=29&&png.every((b,i)=>bytes[i]===b)&&view.getUint32(8)===13&&view.getUint32(12)===0x49484452)
  return limit(view.getUint32(16),view.getUint32(20),'image/png');
 if(bytes.length>=4&&view.getUint16(0)===0xffd8){
  // Read a bounded header, not EXIF or image metadata. The decoder independently verifies it.
  for(let offset=2;offset+4<=bytes.length;){
   if(bytes[offset++]!==255)break;
   while(offset<bytes.length&&bytes[offset]===255)offset++;
   if(offset+3>bytes.length)break;
   const marker=bytes[offset++],length=view.getUint16(offset);
   if(marker===0xda||marker===0xd9||length<2||offset+length>bytes.length)break;
   if([0xc0,0xc1,0xc2].includes(marker)&&length>=8)
    return limit(view.getUint16(offset+5),view.getUint16(offset+3),'image/jpeg');
   offset+=length;
  }
 }
 throw Error('Choose a readable PNG or JPEG screenshot');
}
function gbVisionGeometry(width,height,rgba){
 // Detect pixel components, not OHLC. Geometry is never treated as verified market data.
 if(!Number.isInteger(width)||!Number.isInteger(height)||width<100||height<60||width>960||height>680||
    !(rgba instanceof Uint8ClampedArray)||rgba.length!==width*height*4)throw Error('Unsupported image dimensions');
 const unreadable=(reason)=>({state:'unreadable',reason,marketDataMatched:false,live:false,executionEligible:false});
 const mask=new Int8Array(width*height),queue=new Int32Array(mask.length);
 let colored=0;
 for(let i=0,j=0;i<mask.length;i++,j+=4){
  const r=rgba[j],g=rgba[j+1],b=rgba[j+2],a=rgba[j+3];
  if(a<200)continue;
  if(g>=75&&g-r>=30&&g-b>=-12)mask[i]=1;
  else if(r>=85&&r-g>=35&&r-b>=20)mask[i]=-1;
  if(mask[i])colored++;
 }
 if(colored<48||colored>mask.length*.22)return unreadable('Clear red and green candles were not detected');
 const pieces=[];
 for(let i=0;i<mask.length;i++){
  const color=mask[i];if(!color)continue;
  let end=0,left=width,right=-1,high=height,low=-1;
  const add=(j)=>{if(mask[j]===color){mask[j]=0;queue[end++]=j;}};
  add(i);
  for(let start=0;start<end;start++){
   const j=queue[start],x=j%width,y=(j-x)/width;
   if(x<left)left=x;if(x>right)right=x;if(y<high)high=y;if(y>low)low=y;
   if(x>0)add(j-1);if(x+1<width)add(j+1);
   if(y>0)add(j-width);if(y+1<height)add(j+width);
  }
  const span=right-left+1,tall=low-high+1;
  if(end>=30&&(span>Math.max(18,width*.08)||tall>height*.85))
   return unreadable('Colored markup, another pane, or a non-candlestick plot was detected');
  if(end<7||span<2||tall<4||span>Math.max(16,width*.05)||left===0||right+1===width||high===0||low+1===height)continue;
  const rows=new Uint16Array(tall);
  for(let p=0;p<end;p++)rows[Math.floor(queue[p]/width)-high]++;
  const body=[];
  for(let y=0;y<tall;y++)if(rows[y]>=Math.max(2,Math.ceil(span*.6)))body.push(y+high);
  if(body.length<2||body.at(-1)-body[0]+1!==body.length)continue;
  const upper=body[0],lower=body.at(-1);
  pieces.push({x:(left+right)/2,width:span,highY:high,lowY:low,openY:color>0?lower:upper,closeY:color>0?upper:lower,direction:color>0?'up':'down'});
  if(pieces.length>150)return unreadable('Too many candidate candle shapes; crop to one chart');
 }
 pieces.sort((a,b)=>a.x-b.x);
 const median=(xs)=>[...xs].sort((a,b)=>a-b)[Math.floor(xs.length/2)];
 const spacing=median(pieces.slice(1).map((v,i)=>v.x-pieces[i].x)),bodyWidth=median(pieces.map(v=>v.width));
 if(pieces.length<12||pieces.length>120||spacing<3||spacing<bodyWidth+1||
    !pieces.some(p=>p.direction==='up')||!pieces.some(p=>p.direction==='down')||
    pieces.slice(1).some((v,i)=>Math.abs(v.x-pieces[i].x-spacing)>Math.max(2,spacing*.22))||
    pieces.some(v=>Math.abs(v.width-bodyWidth)>Math.max(2,bodyWidth*.46)))
  return unreadable('One uninterrupted, evenly spaced candle sequence is required');
 const peaks=[],troughs=[];
 for(let i=1;i<pieces.length-1;i++){
  const p=pieces[i],a=pieces[i-1],b=pieces[i+1];
  if(p.highY+1<Math.min(a.highY,b.highY))peaks.push({x:p.x,y:p.highY,kind:'high'});
  if(p.lowY-1>Math.max(a.lowY,b.lowY))troughs.push({x:p.x,y:p.lowY,kind:'low'});
 }
 const drift=(v)=>v.length<2?0:v.at(-2).y-v.at(-1).y;
 const a=drift(peaks),b=drift(troughs),structure=a>2&&b>2?'rising_swings':a< -2&&b< -2?'falling_swings':'mixed_or_insufficient';
 return {state:'image_structure_only',candles:pieces,pivots:[...peaks,...troughs].sort((a,b)=>a.x-b.x),
  structure,marketDataMatched:false,instrument:null,interval:null,priceLevels:null,indicators:null,live:false,executionEligible:false};
}
function gbVisionAcquired(day,stamp,nowMs){
 // A stored-history label or nonempty timestamp is not acquisition evidence.
 // Require a canonical dated, timezone-aware receipt and a completed IST day.
 if(!gbVisionDay(day)||typeof stamp!=='string'||
    !/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.test(stamp)||
    !gbVisionDay(stamp.slice(0,10))||!Number.isFinite(nowMs))return false;
 const at=Date.parse(stamp);
 if(!Number.isFinite(at)||at>nowMs)return false;
 const ist=ms=>new Date(ms+19800000).toISOString().slice(0,10);
 return ist(at)>=day&&day<ist(nowMs);
}
function gbMatchDaily(candles, report, scope, lastDay, nowMs=Date.now()){
 if(!Array.isArray(candles)||candles.length<12||candles.length>120||!gbVisionDay(lastDay)||
    report?.live!==false||report.execution_eligible!==false||report.status!=='stored_history'||
    gbVisionKey(report)!==gbVisionKey(scope)||!report.instrument?.id||
    report.source!=='stored_yahoo_daily'||!Array.isArray(report.bars)||report.bars.length>6000)
  throw Error('Verified daily observations unavailable for the selected instrument');
 const idx=report.bars.findIndex(b=>b.day===lastDay);
 if(idx<candles.length-1)throw Error('Not enough stored daily candles through the selected date');
 if(report.bars.some((b,i)=>i!==idx&&b?.day===lastDay))throw Error('Ambiguous stored daily cutoff');
 const bars=report.bars.slice(idx+1-candles.length,idx+1);
 const values=[],pixels=[],bkeys=['open','high','low','close'],ckeys=['openY','highY','lowY','closeY'];
 for(let i=0;i<bars.length;i++){
  const b=bars[i],c=candles[i];
  if(!gbVisionDay(b.day)||(i&&b.day<=bars[i-1].day)||b.price_basis!=='auto_adjust_false'||
     !gbVisionAcquired(b.day,b.fetched_at,nowMs)||!bkeys.every(k=>typeof b[k]==='string'&&/^\d{1,12}(?:\.\d{1,12})?$/.test(b[k])&&Number(b[k])>0)||
     !ckeys.every(k=>Number.isFinite(c[k])))throw Error('Stored dates, prices, acquisition or price basis are unverified');
  const [o,h,l,k]=bkeys.map(key=>Number(b[key]));
  if(h<Math.max(o,k)||l>Math.min(o,k)||o===k||c.direction!==(k>o?'up':'down'))
   throw Error('Candle directions or price ranges do not match');
  values.push(o,h,l,k);pixels.push(...ckeys.map(key=>c[key]));
 }
 const lo=Math.min(...values),hi=Math.max(...values);
 if(hi<=lo||Math.max(...pixels)-Math.min(...pixels)<36)throw Error('Too little variation to match candle geometry');
 const x=values.map(v=>(v-lo)/(hi-lo));
 const avg=(arr)=>arr.reduce((a,b)=>a+b,0)/arr.length;
 const xm=avg(x),ym=avg(pixels);
 const slope=x.reduce((n,v,i)=>n+(v-xm)*(pixels[i]-ym),0)/x.reduce((n,v)=>n+(v-xm)**2,0);
 const errors=x.map((v,i)=>Math.abs(pixels[i]-(ym+slope*(v-xm))));
 if(!Number.isFinite(slope)||slope>=0||Math.max(...errors)>2.5||Math.sqrt(avg(errors.map(e=>e*e)))>1.05)
  throw Error('Screenshot geometry does not match the stored daily window');
 // Standards use this exact visible sample only. No additional implied warm-up, live order or prediction.
 const closes=bars.map(b=>Number(b.close));
 return {count:bars.length,first:bars[0].day,last:bars.at(-1).day,fetched:bars.at(-1).fetched_at,
  sma20:closes.length>=20?avg(closes.slice(-20)):null,low:lo,high:hi};
}
"""

AI_JS = r"""
let gbRevision=0,gbJournalRevision=0,gbScoreRequest=0,gbScoreTimer=null,gbContextMode='instrument';
let gbVisionRevision=0;
let gbVisionCandidate=null;
""" + VISION_CORE_JS + r"""
function gbClearVisionMatch(){
 $('gbVisionMarket').replaceChildren();$('gbVisionMatch').disabled=!gbVisionCandidate||!instrumentSelection||!gbCopilotDay($('gbVisionLast').value);
}
$('gbVisionLast').oninput=gbClearVisionMatch;
$('gbVisionMatch').onclick=async()=>{
 const candidate=gbVisionCandidate,last=$('gbVisionLast').value,member=instrumentSelection?{...instrumentSelection}:null;
 if(!candidate||!member||!gbCopilotDay(last)||$('gbPanel').hidden||$('workspace').hidden)return;
 const gen=epoch,out=$('gbVisionMarket'),req=++gbVisionRevision;
 const active=()=>gen===epoch&&req===gbVisionRevision&&candidate===gbVisionCandidate&&last===$('gbVisionLast').value&&
   gbInstrumentKey(member)===gbInstrumentKey(instrumentSelection)&&!$('gbPanel').hidden&&!$('workspace').hidden;
 $('gbVisionMatch').disabled=true;out.textContent='Comparing stored daily candles. Image stays in this tab.';
 try{
  const report=await api('/api/workspace/instrument/research',{exchange:member.exchange,symbol:member.symbol});
  if(!active())return;
  const matched=gbMatchDaily(candidate,report,member,last);
  out.replaceChildren(node('p',member.exchange+' '+member.symbol+' · '+matched.count+' daily candles match the selected stored window ('+
    matched.first+' to '+matched.last+'). Shape match only; screenshot labels unverified.'),
   node('p','Source: stored Yahoo daily data · Acquired '+matched.fetched+
    ' · unadjusted price basis · SMA 20: '+(matched.sma20===null?'insufficient matching observations':matched.sma20.toFixed(4))),
   node('p','Historical range '+matched.low+' to '+matched.high+
    '. Outside move invalidates the range. Verify new prices and costs. No trade signal or execution.'));
 }catch(e){if(active())out.textContent=e.message+'. No indicators shown.';}
 finally{if(active())$('gbVisionMatch').disabled=false;}
};
function gbResetVision(){
 gbVisionRevision++;gbVisionCandidate=null;$('gbVisionLast').value='';gbClearVisionMatch();$('gbVisionFile').value='';$('gbVisionScan').disabled=true;$('gbVisionResult').replaceChildren();$('gbVision').open=false;
}
$('gbVisionFile').onchange=()=>{
 gbVisionRevision++;gbVisionCandidate=null;gbClearVisionMatch();$('gbVisionResult').replaceChildren();$('gbVisionScan').disabled=!$('gbVisionFile').files?.length;
};
$('gbVisionScan').onclick=async()=>{
 const file=$('gbVisionFile').files?.[0];
 if(!file||$('gbPanel').hidden||$('workspace').hidden)return;
 const gen=epoch,req=++gbVisionRevision,out=$('gbVisionResult');
 const current=()=>gen===epoch&&req===gbVisionRevision&&!$('gbPanel').hidden&&!$('workspace').hidden;
 gbVisionCandidate=null;gbClearVisionMatch();$('gbVisionScan').disabled=true;out.textContent='Analyzing candles locally…';
 let bitmap=null;
 try{
  if(!file.size||file.size>GB_VISION_MAX_FILE)throw Error('Screenshot must be 5 MB or less');
  const header=gbVisionHeader(new Uint8Array(await file.slice(0,65536).arrayBuffer()));
  if(!current())return;
  bitmap=await createImageBitmap(file,{imageOrientation:'none'});
  if(!current())return;
  if(bitmap.width!==header.width||bitmap.height!==header.height)throw Error('Screenshot dimensions do not match its header');
  const scale=Math.min(1,960/bitmap.width,680/bitmap.height),canvas=document.createElement('canvas');
  canvas.width=Math.floor(bitmap.width*scale);canvas.height=Math.floor(bitmap.height*scale);
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  if(!ctx)throw Error('Local screenshot analysis is unavailable in this browser');
  ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
  const result=gbVisionGeometry(canvas.width,canvas.height,ctx.getImageData(0,0,canvas.width,canvas.height).data);
  if(result.state!=='image_structure_only'){out.textContent=result.reason+'. No analysis or indicators shown.';return;}
  const structure={rising_swings:'Recent visible swings rise',falling_swings:'Recent visible swings fall',mixed_or_insufficient:'Direction unclear from recent visible swings'}[result.structure];
  out.replaceChildren(node('p',structure+' · '+result.candles.length+' visible candles'),
   node('p','Image geometry only. Instrument, timeframe and stored market-data match are unverified. No prices, indicators, entry signals or orders.'));
  for(const p of result.pivots){
   ctx.beginPath();ctx.strokeStyle=p.kind==='high'?'#ffd36e':'#80ddff';ctx.lineWidth=2;
   ctx.arc(p.x,p.y,4,0,Math.PI*2);ctx.stroke();
  }
  gbVisionCandidate=result.candles;gbClearVisionMatch();
  canvas.setAttribute('role','img');canvas.setAttribute('aria-label','Selected screenshot with labeled visual swing points');
  out.append(canvas,node('p','Gold rings: local highs. Blue rings: local lows. Not tradable levels.'));
 }catch(e){if(current())out.textContent=e.message||'Screenshot could not be analyzed';}
 finally{bitmap?.close();if(current())$('gbVisionScan').disabled=false;}
};
function gbInstrumentKey(value){
 return value?String(value.exchange)+':'+String(value.symbol):null;
}
let gbOptionRev=0;
function gbVisibleOptionModels(){
 const lab=typeof dockCurrent==='function'?dockCurrent():null,canvas=$('dockCanvas');
 if(!lab||lab.kind!=='options'||!canvas?.getClientRects().length)return [];
 const rendered=new Set([...canvas.querySelectorAll('[data-panel]')].map(el=>el.dataset.panel));
 return lab.panels.filter(p=>!p.collapsed&&rendered.has(p.id)&&['premium','strikes','payoff','greeks','surface','parity'].includes(p.tool));
}
function gbResetOptions(){
 gbOptionRev++;$('gbOptionPanel').replaceChildren();$('gbOptionRun').disabled=true;
 $('gbOptionResult').replaceChildren();$('gbOptionReview').open=false;
}
$('gbOptionPanels').onclick=()=>{
 gbOptionRev++;
 const entries=gbVisibleOptionModels();
 $('gbOptionPanel').replaceChildren(new Option('Choose an Options Lab model',''),
   ...entries.map((p,i)=>new Option(DOCK_TOOLS[p.tool][0]+' · '+(i+1),p.id)));
 $('gbOptionRun').disabled=true;$('gbOptionResult').textContent=entries.length?'':'No visible Options Lab model.';
};
$('gbOptionPanel').onchange=()=>{
 gbOptionRev++;$('gbOptionResult').replaceChildren();$('gbOptionRun').disabled=!$('gbOptionPanel').value;
};
$('gbOptionRun').onclick=async()=>{
 const host=$('gbOptionResult'),panel=gbVisibleOptionModels().find(p=>p.id===$('gbOptionPanel').value);
 if(!panel||$('gbPanel').hidden||$('workspace').hidden)return;
 const lab=dockCurrent(),draft=dockPanelContext(panel,lab).draft;
 if(!draft?.legs?.length){host.textContent='Select exact contracts and model assumptions.';return;}
 const gen=epoch,rev=++gbOptionRev,req=dockRequest,change=dockMutation;
 const active=()=>epoch===gen&&gbOptionRev===rev&&dockRequest===req&&dockMutation===change&&panel.id===$('gbOptionPanel').value&&
   dockCurrent()===lab&&gbVisibleOptionModels().includes(panel)&&!$('gbPanel').hidden&&!$('workspace').hidden;
 $('gbOptionRun').disabled=true;host.textContent='Loading model assumptions…';
 try{
  const r=await api('/api/workspace/labs/options/model',{draft});
  if(!active())return;
  if(r.model_only!==true||r.execution_eligible!==false||r.quotes_available!==false||!Array.isArray(r.legs)||
     r.legs.length!==draft.legs.length||r.legs.length>12||r.legs.some((x,i)=>!Number.isFinite(x.model_price)||
       x.expiry!==draft.legs[i].expiry||x.option_type!==draft.legs[i].option_type||Number(x.strike)!==Number(draft.legs[i].strike)))
   throw Error('Options model scope did not match the selected draft');
  host.replaceChildren(node('p','Modeled premium and reverse analysis. Observed LTP unavailable. No orders or market quotes.'));
  for(const item of r.legs)host.append(node('p',item.expiry+' · '+item.strike+' '+item.option_type+
    ' · assumed entry '+item.entry+' · model premium '+item.model_price+' · inverse spot '+
    (item.inverse_spot?.value??'unavailable')+' · inverse IV '+(item.inverse_iv_pct?.value??'unavailable')));
 }catch(e){if(active())host.textContent=e.message;}
 finally{if(gen===epoch&&rev===gbOptionRev&&!$('gbPanel').hidden)$('gbOptionRun').disabled=!gbVisibleOptionModels().includes(panel);}
};
const gbCopilotHostActive=()=>!$('workspace').hidden&&!$('gbPanel').hidden&&$('gbCopilot').open;
""" + WORKSPACE_COPILOT_JS + r"""
""" + PROMPT_JS + r"""
function gbCheckReply(r,query){
 const {task,instrument}=gbCommandScope(query);
 if(!r||r.task!==task||r.brand!=='GB AI'||r.mode!=='deterministic_read_only'||r.model_connected!==false||
    r.voice_enabled!==false||r.live!==false||r.execution_eligible!==false||!Array.isArray(r.evidence)||r.evidence.length>50)
  throw Error('Unexpected command response scope');
 if(gbInstrumentKey(r.instrument)!==gbInstrumentKey(instrument))throw Error('Unexpected research instrument');
 const cutoff=instrument?query.through_day:null;
 if((r.through_day??null)!==(cutoff??null)||(cutoff&&r.as_of&&r.as_of>cutoff))throw Error('Unexpected research date or evidence cutoff');
 const v=r.structure_analysis;
 if(v){
  const receiptRequired=v.version==='v5_structure_v2'||v.observation_receipt_version===2;
  if(task!=='structure'||v.live!==false||v.execution_eligible!==false||!['v5_structure_v1','v5_structure_v2'].includes(v.version)||
     (v.observation_receipt_version!==undefined&&v.observation_receipt_version!==2)||
     (receiptRequired&&(typeof v.observation_sha256!=='string'||!/^[a-f0-9]{64}$/.test(v.observation_sha256))))
   throw Error('Invalid structure scope');
 }
}
let gbBlindRevision=0,gbBlindReceipt=null,gbBlindAuditRevision=0,gbBlindAuditNext=null;
function gbResetBlindAudit(){
 gbBlindAuditRevision++;gbBlindAuditNext=null;$('gbBlindAuditStatus').replaceChildren();
 $('gbBlindAuditRows').replaceChildren();$('gbBlindCalibrationMetrics')?.replaceChildren();$('gbBlindAuditMore').disabled=true;
}
const gbAdminBox=$('admin');
if(gbAdminBox?.append){
 gbAdminBox.append($('gbBlindOwner'));$('gbBlindOwner').hidden=false;
}
async function gbLoadBlindAudit(older){
 if($('gbBlindOwner').hidden||$('admin')?.hidden!==false||$('workspace').hidden)return;
 if(!older){gbBlindAuditNext=null;$('gbBlindAuditRows').replaceChildren();$('gbBlindCalibrationMetrics')?.replaceChildren();}
 if(older&&!gbBlindAuditNext)return;
 const gen=epoch,rev=++gbBlindAuditRevision,host=$('gbBlindAuditStatus');
 const active=()=>gen===epoch&&rev===gbBlindAuditRevision&&$('admin')?.hidden===false&&!$('gbBlindOwner').hidden;
 $('gbBlindAuditMore').disabled=true;host.textContent='Loading private evidence…';
 try{
  const r=await api('/api/admin/gb-ai/blind-research',{before:gbBlindAuditNext});
  if(!active())return;
  if(r.state!=='owner_audit'||r.execution_eligible!==false||!Array.isArray(r.items)||r.items.length>15)
   throw Error('Invalid owner audit response');
  for(const item of r.items){
   const x=item.summary;
   if(!x||!['blind_lock','blind_reveal','blind_evaluation'].includes(item.event)||!gbInstrumentKey(x.context)||!/^[a-f0-9]{64}$/.test(x.digest))
    throw Error('Invalid evidence receipt');
   $('gbBlindAuditRows').append(node('li',item.event+' · '+gbInstrumentKey(x.context)+' · '+x.observation_day+' · SHA-256 '+x.digest));
  }
  gbBlindAuditNext=r.next??null;$('gbBlindAuditMore').disabled=!gbBlindAuditNext;
  const cal=r.calibration;
  const evidenceText=$('gbBlindAuditRows').children.length?'Private evidence receipts.':'No saved evidence receipts.';
  if(cal&&cal.version==='blind_prior_signed_return_frequency_v1'){
   host.textContent=evidenceText+' · Distinct heldout '+cal.unique_samples+' · scored '+cal.scored+' · abstained '+cal.abstained+
     ' · repeated excluded '+cal.repeated_samples_excluded+' · accuracy '+(cal.accuracy_pct??'Unavailable')+
     '% · mean Brier '+(cal.mean_multiclass_brier??'Unavailable')+'. '+cal.method;
   const metrics=$('gbBlindCalibrationMetrics');if(metrics){metrics.replaceChildren();
    for(const x of cal.by_regime)metrics.append(node('li','Regime '+x.regime+' · scored '+x.scored+' · errors '+x.errors+' · abstained '+x.abstained));
    for(const x of cal.calibration)metrics.append(node('li','Confidence '+x.confidence_lower_pct+'–'+x.confidence_upper_pct+'% · '+x.count+' samples · mean '+x.mean_confidence_pct+'% · observed accuracy '+x.observed_accuracy_pct+'%'));}
  }else host.textContent=evidenceText;
 }catch(e){if(active())host.textContent=e.message;}
}
$('gbBlindAudit').onclick=()=>gbLoadBlindAudit(false);
$('gbBlindAuditMore').onclick=()=>gbLoadBlindAudit(true);
$('gbBlindForget').onclick=async()=>{
 if($('gbPanel').hidden||$('workspace').hidden||!confirm('Permanently delete your saved blind research receipts?'))return;
 const gen=epoch,req=++gbBlindRevision;
 const active=()=>gen===epoch&&req===gbBlindRevision&&!$('gbPanel').hidden&&!$('workspace').hidden;
 try{
  const r=await api('/api/workspace/gb-ai/blind-forget',{});
  if(active()&&r.state==='forgotten'){
   gbClearBlind();gbResetBlindAudit();$('gbBlindResult').textContent='Blind research receipts removed.';
  }
 }catch(e){if(active())$('gbBlindResult').textContent=e.message;}
};
function gbBlindQuery(member,day){
 if(!member||!gbCopilotDay(day))throw Error('Select an instrument and a completed IST date');
 return {command:'Hey GB research',context:{exchange:member.exchange,symbol:member.symbol},through_day:day};
}
function gbBlindClose(r){
 const entries=r.evidence.filter(x=>x?.label==='Stored close');
 const v=entries[0]?.value;
 if(entries.length!==1||typeof v!=='string'||!/^\d{1,18}(?:\.\d{1,18})?$/.test(v)||!/[1-9]/.test(v))
  throw Error('No verified stored close for that cutoff');
 const [whole,fraction='']=v.split('.');
 return {label:v,integer:BigInt(whole+fraction.padEnd(18,'0'))};
}
function gbBlindBaseline(r,member,cutoff){
 gbCheckReply(r,gbBlindQuery(member,cutoff));
 const close=gbBlindClose(r);
 if(!gbCopilotDay(r.as_of)||r.as_of>cutoff||typeof r.source!=='string'||!/^[a-z][a-z0-9_-]{0,79}$/i.test(r.source))
  throw Error('Baseline source or observation date is unavailable');
 const rule=r.rule_analysis;
 if(rule&&(rule.as_of!==r.as_of||!['long','cash'].includes(rule.signal)))throw Error('Historical rule scope did not match the baseline');
 return Object.freeze({member:Object.freeze({exchange:member.exchange,symbol:member.symbol}),instrument:gbInstrumentKey(member),
   cutoff,observationDay:r.as_of,source:r.source,close:close.label,integer:close.integer,rule:rule?.signal??null,
   receiptId:r.receipt_id??null,digest:r.evidence_sha256??null,laterEvidenceAvailable:false});
}
function gbBlindReveal(r,baseline,day){
 if(!baseline)throw Error('Lock a historical baseline first');
 if(!gbCopilotDay(day)||day<=baseline.cutoff)throw Error('Choose a reveal date after the locked cutoff');
 gbCheckReply(r,gbBlindQuery(baseline.member,day));
 if(!gbCopilotDay(r.as_of)||r.as_of<=baseline.cutoff)throw Error('No new observation after the cutoff in that window');
 if(r.source!==baseline.source)throw Error('The reveal uses a different market-data source');
 const close=gbBlindClose(r);
 return {direction:close.integer>baseline.integer?'higher':close.integer<baseline.integer?'lower':'unchanged',close:close.label,observationDay:r.as_of};
}
function gbClearBlind(){
 gbBlindRevision++;gbBlindReceipt=null;$('gbBlindBaseline').replaceChildren();$('gbBlindResult').replaceChildren();
 $('gbBlindThrough').value='';$('gbBlindThrough').disabled=true;$('gbBlindReveal').disabled=true;
 $('gbBlindLock').disabled=!instrumentSelection||!gbCopilotDay($('gbBlindCutoff').value);
}
function gbResetBlind(){
 $('gbBlindCutoff').value='';gbClearBlind();gbResetBlindAudit();$('gbBlind').open=false;
}
$('gbBlindCutoff').oninput=gbClearBlind;
$('gbBlindThrough').oninput=()=>{
 gbBlindRevision++;$('gbBlindResult').replaceChildren();
 $('gbBlindReveal').disabled=!gbBlindReceipt||!gbCopilotDay($('gbBlindThrough').value)||$('gbBlindThrough').value<=gbBlindReceipt.cutoff;
};
$('gbBlindLock').onclick=async()=>{
 if($('gbPanel').hidden||$('workspace').hidden||!instrumentSelection)return;
 const member={...instrumentSelection},cutoff=$('gbBlindCutoff').value;
 gbClearBlind();const gen=epoch,req=gbBlindRevision,status=$('gbBlindBaseline');
 const active=()=>gen===epoch&&req===gbBlindRevision&&!$('gbPanel').hidden&&!$('workspace').hidden&&
  gbInstrumentKey(member)===gbInstrumentKey(instrumentSelection);
 status.textContent='Loading observations through cutoff…';$('gbBlindLock').disabled=true;
 try{
  const query=gbBlindQuery(member,cutoff);
  const r=await api('/api/workspace/gb-ai/blind-lock',{context:query.context,through_day:cutoff});
  if(!active())return;
  if(typeof r.receipt_id!=='string'||!/^[0-9a-f-]{36}$/.test(r.receipt_id)||!/^[a-f0-9]{64}$/.test(r.evidence_sha256))
   throw Error('Server evidence lock was not verified');
  gbBlindReceipt=gbBlindBaseline(r,member,cutoff);
  const x=gbBlindReceipt;
  status.textContent=x.instrument+' · locked through '+cutoff+' · last stored close '+x.close+' ('+x.observationDay+') · '+x.source+
   ' · '+(x.rule?'Historical rule state: '+x.rule:'Historical rule unavailable; insufficient sample')+
   '. Later data not fetched. Evidence SHA-256 '+x.digest+
   (r.blind_calibration?' · Retrospective heldout calibration '+r.blind_calibration.state+' · training returns '+r.blind_calibration.training_count:'');
  $('gbBlindThrough').disabled=false;
 }catch(e){if(active())status.textContent=e.message;}
 finally{if(active())$('gbBlindLock').disabled=false;}
};
$('gbBlindReveal').onclick=async()=>{
 const baseline=gbBlindReceipt,day=$('gbBlindThrough').value;
 if(!baseline||day<=baseline.cutoff||$('gbPanel').hidden||$('workspace').hidden)return;
 const gen=epoch,req=++gbBlindRevision,out=$('gbBlindResult');
 const active=()=>gen===epoch&&req===gbBlindRevision&&gbBlindReceipt===baseline&&!$('gbPanel').hidden&&!$('workspace').hidden&&
  gbInstrumentKey(instrumentSelection)===baseline.instrument;
 $('gbBlindReveal').disabled=true;out.textContent='Loading later observations…';
 try{
  const r=await api('/api/workspace/gb-ai/blind-reveal',{receipt_id:baseline.receiptId,through_day:day});
  if(!active())return;
  if(r.receipt_id!==baseline.receiptId||r.baseline_sha256!==baseline.digest||!/^[a-f0-9]{64}$/.test(r.evidence_sha256))
   throw Error('Server evidence receipt did not match the locked baseline');
  const outcome=gbBlindReveal(r,baseline,day);
  out.textContent='Later stored close '+outcome.close+' on '+outcome.observationDay+' was '+outcome.direction+' versus the locked baseline. '+
   'Observation only, not a fill or trade result. ';
  const cal=r.blind_calibration;
  if(cal?.state==='scored')out.textContent+='First heldout '+cal.test_day+' · empirical category '+cal.classification+' versus '+cal.actual_direction+' · Brier '+cal.brier+'. Retrospective calibration only; no forecast certification.';
  else if(cal?.state==='abstained')out.textContent+='Heldout calibration abstained: '+cal.reason+'.';
  else out.textContent+='No heldout calibration evidence.';
 }catch(e){if(active())out.textContent=e.message==='no_new_blind_observation'?'No new observation after the cutoff in that window':e.message;}
 finally{if(active())$('gbBlindReveal').disabled=false;}
};
function gbDrawLevelsAndGaps(out,r){
 if(r.task==='levels'){
  const v=r.levels_analysis;
  out.append(node('h3','Confirmed historical swing levels'));
  if(v?.state!=='ok'||!Array.isArray(v.levels)||!v.levels.length)out.append(node('p','No confirmed swing levels in the stored sample.'));
  else{
   const list=node('ul','');
   for(const x of v.levels.slice(0,30))list.append(node('li',x.kind+' · ₹'+x.price+' · '+x.touches+' observed swing points'));
   out.append(list,node('p','Levels use later observations for swing confirmation. They are not entry, target or stop orders.'));
  }
 }else if(r.task==='gaps'){
  const v=r.gap_analysis;
  out.append(node('h3','Historical opening gap fills'));
  if(v?.state!=='ok')out.append(node('p','Gap evidence unavailable for this sample.'));
  else for(const side of ['up','down']){
   const p=v[side];
   out.append(node('p',side+' gaps · '+(p?.n??'Unavailable')+' observed'+(p?.state==='ok'?
    ' · filled '+p.fill_rate_pct+'% · 95% interval lower bound '+p.fill_rate_wilson_low_pct+'%':' · insufficient evidence for a fill rate')));
  }
 }
}
function journalActive(gen,rev){return gen===epoch&&rev===gbJournalRevision&&!$('gbPanel').hidden&&!$('workspace').hidden;}
function journalEntry(p){return p.exchange+' '+p.symbol+' · '+p.rule.signal+' · evidence '+p.rule.as_of+' · captured '+p.recorded_day;}
function stopScoreTimer(){
 if(gbScoreTimer!==null){clearTimeout(gbScoreTimer);gbScoreTimer=null;}
}
function scheduleScorecard(gen,rev){
 stopScoreTimer();
 if(!journalActive(gen,rev)||!$('gbAutoScore').checked)return;
 gbScoreTimer=setTimeout(()=>{
  gbScoreTimer=null;
  if(!journalActive(gen,rev)||!$('gbAutoScore').checked)return;
  if(document.hidden){scheduleScorecard(gen,rev);return;}
  loadScorecard(gen,rev);
 },60000);
}
async function loadScorecard(gen,rev){
 if(!journalActive(gen,rev))return;
 stopScoreTimer();
 const request=++gbScoreRequest,active=()=>journalActive(gen,rev)&&request===gbScoreRequest;
 const host=$('gbScorecardResult');host.textContent='Evaluating saved outcomes…';
 try{
  const data=await api('/api/workspace/gb-ai/scorecard');
  if(!active())return;
  if(data.execution_eligible!==false||data.point_in_time_verified!==false||data.scope!=='latest_100_saved')throw Error('Invalid scorecard scope');
  host.replaceChildren(node('p','Latest saved entries · '+data.evaluated_at+(data.truncated?' · truncated to 100':'')));
  const grid=node('div','');grid.className='research-grid';
  for(const [label,value] of [['Saved entries',data.counts.saved],['Pending outcomes',data.counts.pending],['Completed outcomes',data.counts.completed],['Active long periods',data.counts.active],['Cash abstentions',data.counts.cash],['Profitable active',data.counts.profitable_active],['Nonprofitable active',data.counts.nonprofitable_active],['Active profitability %',data.active_profit_rate_pct],['Mean rule return %',data.mean_rule_return_pct],['Mean excess return (pp)',data.mean_excess_return_pp]]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);
  }
  host.append(grid);
  for(const warning of data.limitations)host.append(node('p',warning));
 }catch(e){if(active())host.textContent=e.message;}
 finally{if(active())scheduleScorecard(gen,rev);}
}
$('gbAutoScore').onchange=()=>{
 if(!$('gbAutoScore').checked){stopScoreTimer();return;}
 if(journalActive(epoch,gbJournalRevision)&&!document.hidden)loadScorecard(epoch,gbJournalRevision);
 else scheduleScorecard(epoch,gbJournalRevision);
};
async function loadJournal(){
 const gen=epoch,rev=++gbJournalRevision,host=$('gbJournalResult');host.textContent='Loading journal…';
 loadScorecard(gen,rev);
 try{
  const data=await api('/api/workspace/gb-ai/journal');
  if(!journalActive(gen,rev))return;
  if(data.execution_eligible!==false)throw Error('Invalid journal scope');
  host.replaceChildren(node('p',data.items.length+' saved entries'+(data.truncated?' (latest 100)':'')));
  for(const entry of data.items){
   const card=node('article','');card.append(node('p',journalEntry(entry)),node('p','Rule: '+entry.rule.rule+' · '+entry.evidence_count+' evidence observations'));
   const btn=node('button','Evaluate outcome');btn.type='button';btn.onclick=async()=>{
    if(!journalActive(gen,rev))return;
    btn.disabled=true;out.textContent='Loading later observations…';
    try{
     const r=await api('/api/workspace/gb-ai/journal/evaluate',{entry_id:entry.entry_id});
     if(!journalActive(gen,rev))return;
     if(r.execution_eligible!==false||r.entry.entry_id!==entry.entry_id)throw Error('Invalid evaluation scope');
     const v=r.outcome;out.replaceChildren(node('p',v.status.replaceAll('_',' ')+' · '+v.observed_count+'/'+v.required_count+' observations'));
     if(v.metrics)out.append(node('p',v.entry_day+' → '+v.exit_day+' · rule '+v.metrics.rule_return_pct+'% · comparator '+v.metrics.benchmark_return_pct+'%'));
     for(const warning of v.limitations)out.append(node('p',warning));
    }catch(e){if(journalActive(gen,rev))out.textContent=e.message;}
    finally{btn.disabled=false;}
   };
   const out=node('div','');card.append(btn,out);host.append(card);
  }
 }catch(e){if(journalActive(gen,rev))host.textContent=e.message;}
}
$('gbLoadJournal').onclick=()=>{$('gbSaveAnalysis').disabled=!instrumentSelection||!!$('gbThroughDay').value;loadJournal();};
$('gbSaveAnalysis').onclick=async()=>{
 if(!instrumentSelection||$('gbThroughDay').value||$('gbPanel').hidden||$('workspace').hidden)return;
 const gen=epoch,rev=++gbJournalRevision,selection={...instrumentSelection},host=$('gbJournalResult');
 stopScoreTimer();$('gbAutoScore').checked=false;
 $('gbSaveAnalysis').disabled=true;$('gbScorecardResult').replaceChildren();host.textContent='Saving evidence…';
 try{
  const p=await api('/api/workspace/gb-ai/journal',selection);
  if(!journalActive(gen,rev))return;
  if(p.execution_eligible!==false||p.symbol!==selection.symbol||p.exchange!==selection.exchange)throw Error('Invalid saved snapshot');
  host.textContent=(p.already_recorded?'First snapshot already saved today: ':'Saved: ')+journalEntry(p);
 }catch(e){if(journalActive(gen,rev))host.textContent=e.message;}
 finally{if(journalActive(gen,rev))$('gbSaveAnalysis').disabled=!instrumentSelection||!!$('gbThroughDay').value;}
};
function clearGBValidation(){$('gbValidation').hidden=true;$('gbValidationResult').replaceChildren();}
function drawGBValidation(v){
 const host=$('gbValidationResult');host.replaceChildren();$('gbValidation').hidden=false;
 if(v.live!==false||v.execution_eligible!==false||v.point_in_time_verified!==false)throw Error('Invalid validation scope');
 host.append(node('p','Fixed rule: '+v.rule),node('p','SMA20 > SMA50 and Kaufman ER14 ≥ 0.30; next observed open to open, '+v.horizon_observations+' observations; illustrative '+v.cost_bps_per_side+' bps per side.'));
 if(v.status==='insufficient_history')host.append(node('p','Insufficient history · at least 81 stored observations required. No performance estimated.'));
 else{
  host.append(node('p','Non-overlapping periods: '+v.sample_count+' · Active long periods: '+v.active_count));
  const metrics=node('div','');metrics.className='research-grid';
  for(const [key,label] of [['strategy_return_pct','Rule net return %'],['benchmark_return_pct','Always-long rolling benchmark %'],['excess_return_pp','Excess return (pp)'],['endpoint_drawdown_pct','Endpoint drawdown %'],['active_win_rate_pct','Active win rate %']]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',v.metrics[key]??'Unavailable'));metrics.append(box);
  }
  host.append(metrics);
  host.append(node('h4','Transaction cost sensitivity · unchanged signals'));
  for(const s of v.cost_sensitivity)host.append(node('p',s.cost_bps_per_side+' bps/side · Rule '+s.rule_return_pct+'% · Rolling benchmark '+s.benchmark_return_pct+'%'));
  const wrap=node('div','');wrap.className='gb-replay-scroll';const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody','');
  const cols=[['signal_day','Signal date'],['entry_day','Entry open'],['exit_day','Exit open'],['signal','Rule'],['efficiency_ratio14','ER14'],['net_return_pct','Rule net %'],['benchmark_return_pct','Benchmark %'],['strategy_index','Rule index'],['benchmark_index','Benchmark index']];
  for(const [,label] of cols)hr.append(node('th',label));head.append(hr);
  for(const p of v.periods){const row=node('tr','');for(const [key] of cols)row.append(node('td',p[key]??'Unavailable'));body.append(row);}
  table.append(head,body);wrap.append(table);host.append(wrap);
 }
 for(const warning of v.limitations)host.append(node('p',warning));
}
function drawGBBootstrap(host,b){
 host.append(node('h4','Monte Carlo · historical block resampling'));
 if(!b){host.append(node('p','Unavailable until walk-forward history is sufficient.'));return;}
 host.append(node('p','Completed test periods: '+b.sample_periods+' · Minimum: '+b.minimum_periods+' · '+b.paths+' scenarios · block length '+b.block_periods+' periods'));
 if(b.status!=='historical_resampling')host.append(node('p','Simulation unavailable: '+b.status.replaceAll('_',' ')));
 else{
  const fields=[['return_p05_pct','Return P5 %'],['return_p50_pct','Return median %'],['return_p95_pct','Return P95 %'],['excess_p05_pp','Excess return P5 (pp)'],['excess_p95_pp','Excess return P95 (pp)'],['drawdown_p95_pct','Endpoint drawdown P95 %'],['loss_path_pct','Historical resampled loss paths %'],['outperform_path_pct','Historical resampled outperforming paths %']];
  const grid=node('div','');grid.className='research-grid';
  for(const [key,label] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',b.metrics[key]??'Unavailable'));grid.append(box);}
  host.append(grid);
 }
 for(const warning of b.limitations)host.append(node('p',warning));
}
function drawGBWalkforward(v){
 const host=$('gbValidationResult');host.replaceChildren();$('gbValidation').hidden=false;
 if(v.live!==false||v.execution_eligible!==false||v.point_in_time_verified!==false)throw Error('Invalid walk-forward scope');
 host.append(node('h4','Chronological walk-forward'),node('p','Stored observations: '+v.history_count+' / cap '+v.history_cap),
  node('p','ER threshold candidates: '+v.thresholds.join(', ')+' · '+v.train_periods+' training periods · '+v.embargo_periods+' embargo · '+v.test_periods+' test periods per fold · '+v.horizon_observations+' observations/period · '+v.cost_bps_per_side+' illustrative bps per side'));
 if(v.status==='insufficient_history')host.append(node('p','Insufficient history · at least '+v.minimum_history+' observations required. No performance estimated.'));
 else{
  const metrics=node('div','');metrics.className='research-grid';
  for(const [key,label] of [['tested_periods','Test periods'],['active_periods','Active periods'],['net_return_pct','Test-only net return %'],['benchmark_return_pct','Rolling always-long test benchmark %'],['excess_return_pp','Excess return (pp)'],['endpoint_drawdown_pct','Endpoint drawdown %'],['active_win_rate_pct','Active win rate %']]){
   const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',v.metrics[key]??'Unavailable'));metrics.append(box);
  }
  const counts=v.metrics.fold_counts;
  host.append(metrics,node('h4','Test folds versus rolling benchmark'),
   node('p','Ahead: '+counts.ahead+' · Tied: '+counts.tied+' · Behind: '+counts.behind));
  const wrap=node('div','');wrap.className='gb-replay-scroll';const table=node('table',''),head=node('thead',''),hr=node('tr',''),body=node('tbody','');
  const cols=[['train_start','Train signal start'],['train_end','Train exit'],['test_signal_start','Test signal start'],['test_entry_start','Test entry'],['test_end','Test exit'],['threshold','Frozen ER threshold'],['active_periods','Active periods'],['train_return_pct','Train net %'],['test_return_pct','Test net %'],['benchmark_return_pct','Test benchmark %'],['excess_return_pp','Excess (pp)'],['benchmark_comparison','Versus benchmark']];
  for(const [,label] of cols)hr.append(node('th',label));head.append(hr);
  for(const f of v.folds){const row=node('tr','');for(const [key] of cols)row.append(node('td',f[key]??'Unavailable'));body.append(row);}
  table.append(head,body);wrap.append(table);host.append(wrap);
 }
 drawGBBootstrap(host,v.bootstrap);
 for(const warning of v.limitations)host.append(node('p',warning));
}
let gbHistoryRev=0,gbHistoryNext=null,gbConfirmForget=false;
function gbForgetReset(){
 gbConfirmForget=false;$('gbHistoryForget').textContent='Forget all chat answers';
}
function gbHistoryClear(){
 gbHistoryRev++;gbHistoryNext=null;gbForgetReset();$('gbHistoryList').replaceChildren();
 $('gbHistoryStatus').replaceChildren();$('gbHistoryMore').disabled=true;
}
async function gbLoadHistory(older){
 if($('gbPanel').hidden||$('workspace').hidden||!$('gbHistory').open)return;
 if(!older)gbHistoryClear();
 if(older&&!gbHistoryNext)return;
 const before=older?gbHistoryNext:null,gen=epoch,req=++gbHistoryRev,out=$('gbHistoryStatus');
 const active=()=>gen===epoch&&req===gbHistoryRev&&!$('gbPanel').hidden&&!$('workspace').hidden&&$('gbHistory').open;
 $('gbHistoryMore').disabled=true;out.textContent='Loading private history…';
 try{
  const r=await api('/api/workspace/gb-ai/history',{before});
  if(!active())return;
  if(r.state!=='history'||!Array.isArray(r.items)||r.items.length>15||r.execution_eligible!==false||
     r.items.some(x=>typeof x.question!=='string'||typeof x.answer!=='string'||typeof x.created_at!=='string'))throw Error('Invalid history response');
  gbHistoryNext=r.next??null;
  for(const x of r.items){
   const entry=node('li','');entry.append(node('strong',x.question),node('pre',x.answer));
   $('gbHistoryList').append(entry);
  }
  out.textContent=$('gbHistoryList').children.length?'Private saved answers.':'No saved answers.';
 }catch(e){if(active())out.textContent='Could not load private history: '+e.message;}
 finally{if(active())$('gbHistoryMore').disabled=!gbHistoryNext;}
}
$('gbHistoryLoad').onclick=()=>gbLoadHistory(false);
$('gbHistoryMore').onclick=()=>gbLoadHistory(true);
$('gbHistory').ontoggle=()=>{if(!$('gbHistory').open)gbHistoryClear();};
$('gbHistoryForget').onclick=async()=>{
 if($('gbPanel').hidden||$('workspace').hidden||!$('gbHistory').open)return;
 if(!gbConfirmForget){
  gbConfirmForget=true;$('gbHistoryForget').textContent='Confirm forgetting all answers';
  $('gbHistoryStatus').textContent='Click again to permanently delete saved answers.';
  return;
 }
 gbHistoryClear();const gen=epoch,req=gbHistoryRev,out=$('gbHistoryStatus');
 const active=()=>gen===epoch&&req===gbHistoryRev&&!$('gbPanel').hidden&&!$('workspace').hidden&&$('gbHistory').open;
 try{
  const r=await api('/api/workspace/gb-ai/forget',{});
  if(active())out.textContent=r.state==='forgotten'?'Saved answers removed.':'Confirmation unavailable.';
 }catch(e){if(active())out.textContent='Could not remove saved answers: '+e.message;}
};
const gbPopupFields=['urgent','market','analysis','screen_context'];
let gbPopupPrefs=null,gbPopupQuiet=null,gbAlertRevision=0,gbShownAlert=null,gbAlertItems=[],gbAlertIgnored=new Set(),gbAlertContext=null;
let gbChartViewport=null,gbChartViewportReport=null,gbDivergenceCache=null;
function gbPopupReset(){
 gbPopupPrefs=null;gbPopupQuiet=null;gbAlertRevision++;gbShownAlert=null;gbAlertItems=[];gbAlertIgnored.clear();gbAlertContext=null;gbChartViewport=null;gbChartViewportReport=null;gbDivergenceCache=null;
 if(!$('gbPopupAlert')?.addEventListener)return;
 $('gbPopupAlert').hidden=true;$('gbAlertActions').hidden=true;$('gbAlertText').textContent='';
 $('gbAlertPreview').setAttribute('aria-expanded','false');
 const form=$('gbPopupSettings');
 form.reset();form.querySelector('fieldset').disabled=true;$('gbPopupSettingsStatus').textContent='';
}
function gbPopupQuietNow(){
 const q=gbPopupQuiet;if(!q)return false;
 const now=new Date(Date.now()+19800000),minute=now.getUTCHours()*60+now.getUTCMinutes();
 return q.start_minute<q.end_minute?minute>=q.start_minute&&minute<q.end_minute:minute>=q.start_minute||minute<q.end_minute;
}
function gbPopupContextMember(){
 if($('workspace').hidden||document.hidden||!instrumentSelection||($('instrumentHome').hidden&&$('instrumentAdvanced').hidden))return null;
 const {exchange,symbol}=instrumentSelection;
 if(!['NSE','BSE'].includes(exchange)||typeof symbol!=='string'||!/^[A-Z0-9][A-Z0-9&._-]{0,39}$/.test(symbol))return null;
 return {exchange,symbol};
}
function gbPopupUseContext(report){
 if(!gbPopupPrefs?.screen_context||!gbPopupPrefs.analysis)return;
 const member=gbPopupContextMember();
 if(!member||!report||report.live!==false||report.execution_eligible!==false||report.source!=='stored_yahoo_daily'
    ||report.exchange!==member.exchange||report.symbol!==member.symbol||report.status!=='stored_history'
    ||!Array.isArray(report.bars)||!report.bars.length)return;
 const last=report.bars.at(-1);
 if(typeof last?.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(last.day)
    ||!/^[0-9]{1,12}(?:\.[0-9]{1,12})?$/.test(String(last.close))||Number(last.close)<=0)return;
 const key=member.exchange+':'+member.symbol;
 const details=[['Stored close',String(last.close)],['Observation date (IST)',last.day]];
 for(const [metric,label] of [['rsi14','RSI 14'],['atr14','ATR 14'],['return_volatility20_pct','20-return volatility %']]){
  const value=report.metrics?.[metric];
  if((typeof value==='number'||typeof value==='string')&&String(value).length<=28&&Number.isFinite(Number(value)))details.push([label,String(value)]);
 }
 gbAlertContext={key:'ctx:'+key+':'+last.day,member:key,priority:1,title:'Stored analysis ready · '+key,
   note:'Review the current instrument’s stored observations. Not a live quote or trade signal.',details};
 gbPopupRenderAlert();
}
function gbPopupRememberIgnored(key){
 if(gbAlertIgnored.size>=80)gbAlertIgnored.delete(gbAlertIgnored.values().next().value);
 gbAlertIgnored.add(key);
}
function gbPopupSetNotices(items,gen){
 if(gen!==epoch||!Array.isArray(items))return;
 const now=Date.now();
 gbAlertItems=items.slice(0,50).filter(i=>{
  const stamp=Date.parse(i?.recorded_at);
  return !i?.read_at&&typeof i?.event_id==='string'&&i.event_id.length===36&&typeof i.message==='string'
   &&Number.isFinite(stamp)&&stamp<=now+60000&&now-stamp<=30*60000&&(i.severity==='critical'||i.category==='market');
 }).map(i=>({key:'notice:'+i.event_id,priority:i.severity==='critical'?3:2,
      title:i.message.slice(0,230),note:'Saved '+i.category+' notification. No orders are sent.',
      details:[['Severity',i.severity],['Recorded',i.recorded_at]],recorded:i.recorded_at}));
 gbPopupRenderAlert();
}
""" + DIVERGENCE_JS + SWING_REVIEW_JS + r"""

function gbPopupChartView(viewport){
 const previous=gbChartViewport;
 const report=viewport&&typeof researchData==='object'?researchData:null;
 if(previous?.startMs===viewport?.startMs&&previous?.endMs===viewport?.endMs&&gbChartViewportReport===report)return;
 gbChartViewport=viewport;gbChartViewportReport=report;
 gbPopupRenderAlert();
}
function gbCurrentDivergence(member){
 if(!member||!gbChartViewport||typeof researchData!=='object'||!researchData||
    $('instrumentAdvanced').hidden||$('storedAdvancedPanel').hidden||runChartSelection||
    !storedRenderer?.stored||storedRenderer.minuteMode)return null;
 const {startMs,endMs}=gbChartViewport, selection=member.exchange+':'+member.symbol;
 const day=Math.floor((Date.now()+19800000)/86400000);
 if(gbDivergenceCache?.report===researchData&&gbDivergenceCache.selection===selection&&
    gbDivergenceCache.startMs===startMs&&gbDivergenceCache.endMs===endMs&&gbDivergenceCache.day===day)
  return gbDivergenceCache.value;
 const v=gbStoredChartRsiDivergence(researchData,member,gbChartViewport);
 let value=null;
 if(v){
  const bull=v.direction==='bullish',pivot=bull?'Price low':'Price high';
  value={key:'rsi:'+v.instrumentId+':'+v.second.day+':'+v.direction,priority:1.5,member:selection,report:researchData,
   title:'সম্ভাব্য '+(bull?'bullish':'bearish')+' RSI divergence · '+selection+' · 1D',
   note:bull?'দাম আগের চেয়ে নিচের low করেছে, কিন্তু একই দুই ক্যান্ডেলে RSI বেশি। এটি সম্ভাব্য reversal setup, নিশ্চিত reversal বা ট্রেড সিগন্যাল নয়।':
             'দাম আগের চেয়ে উপরের high করেছে, কিন্তু একই দুই ক্যান্ডেলে RSI কম। এটি সম্ভাব্য reversal setup, নিশ্চিত reversal বা ট্রেড সিগন্যাল নয়।',
   details:[['ইন্সট্রুমেন্ট',selection],['টাইমফ্রেম ও সূচক','1D · '+v.indicator],
    ['প্রথম pivot · '+v.first.day,pivot+' ₹'+v.first.price+' · RSI '+v.first.rsi],
    ['দ্বিতীয় pivot · '+v.second.day,pivot+' ₹'+v.second.price+' · RSI '+v.second.rsi],
    ['দ্বিতীয় pivot মেলার তারিখ',v.confirmedDay],['সর্বশেষ সেভ করা বন্ধ ক্যান্ডেল',v.asOfDay],
    ['দামের উৎস','Stored Yahoo daily OHLCV · live নয়']]};
 }
 gbDivergenceCache={report:researchData,selection,startMs,endMs,day,value};
 return value;
}

function gbShowChartSwingReview(host){
 const member=gbPopupContextMember();
 const safe=member&&gbChartViewport&&!$('instrumentAdvanced').hidden&&!$('storedAdvancedPanel').hidden&&
       !runChartSelection&&storedRenderer?.stored&&!storedRenderer.minuteMode;
 if(!safe){
  gbChatBubble('assistant','এই প্রশ্নটি শেয়ারের খোলা Advanced Chart-এ করো। অন্য চার্টের ডেটা ধরে উত্তর দেব না।');return;
 }
 const report=gbStoredSwingReview(researchData,member,gbChartViewport);
 if(!report){
  gbChatBubble('assistant','এই খোলা চার্টে যথেষ্ট সাম্প্রতিক, যাচাই করা 1D বন্ধ ক্যান্ডেল নেই। তাই setup বা entry যাচাই করা যাচ্ছে না।');return;
 }
 const up=report.state==='watch_up',down=report.state==='watch_down';
 const level=v=>'₹'+v.toLocaleString('en-IN',{maximumFractionDigits:4});
 const status=up?'সম্ভাব্য ঊর্ধ্বমুখী swing setup নজরে রাখার মতো।':
              down?'সম্ভাব্য নিম্নমুখী swing setup নজরে রাখার মতো।':
              'এই নিয়মে এখন স্পষ্ট swing setup মেলেনি।';
 gbChatBubble('assistant',status);
 const data=researchData;
 const see=node('button','See analysis');see.type='button';
 see.onclick=()=>gbOpenInstrumentEvidence(member,data,details=>{
 const rows=[['স্ক্রিনের চার্ট',report.exchange+':'+report.symbol+' · '+report.timeframe],
  ['শেষ বন্ধ ক্যান্ডেল',report.day+' · '+level(report.close)],
  ['SMA 20 / SMA 50',level(report.sma20)+' / '+level(report.sma50)],
  ['ATR 14',level(report.atr)]];
 if(report.high)rows.push(['মেলা swing high · '+report.high.day,level(report.high.price)]);
 if(report.low)rows.push(['মেলা swing low · '+report.low.day,level(report.low.price)]);
 details.append(node('h4','Swing · '+report.exchange+':'+report.symbol),node('p',status));
 labTable(details,['Evidence','Value'],rows);
 if(up||down){
  const boundary=up?report.high.price:report.low.price,invalid=up?report.low.price:report.high.price;
  details.append(node('p','পরের 1D ক্যান্ডেল '+level(boundary)+(up?'–এর ওপরে':'–এর নিচে')+' বন্ধ হয় কি না, সেটা আগে দেখো।'),
    node('p','বন্ধ দাম '+level(invalid)+(up?'–এর নিচে':'–এর ওপরে')+' গেলে এই setup আর মেলে না।'));
 }
 details.append(node('p','Confidence: এই নিয়মের জন্য calibrated নয়। Accuracy: আলাদা পরীক্ষার ফল পাওয়া যায়নি।'));
 details.append(node('p','সেভ করা daily candles · লাইভ কোট নয়। এই ফল কোনো Buy/Sell নির্দেশ বা অর্ডার নয়।'));
 });host.append(see);
}
function gbOpenInstrumentEvidence(member,source,render){
 if($('workspace').hidden||!instrumentSelection||instrumentSelection.symbol!==member.symbol||
    instrumentSelection.exchange!==member.exchange||researchData!==source)return;
 closeGBChat();showInstrumentPage('instrumentHome');
 const host=$('researchAIEvidence');
 host.replaceChildren();
 render(host);
 const section=$('researchAI');section.tabIndex=-1;
 section.scrollIntoView({block:'start'});section.focus({preventScroll:true});
}
function gbPopupRenderAlert(){
 const host=$('gbPopupAlert');if(!host?.addEventListener)return;
 const quiet=gbPopupQuietNow(),m=gbPopupContextMember(),mkey=m?m.exchange+':'+m.symbol:null;
 let candidate=null;
 if(gbPopupPrefs&&gbChatPanel.hidden&&!$('workspace').hidden&&!document.hidden){
  const rows=gbAlertItems.filter(x=>!gbAlertIgnored.has(x.key)&&(x.priority===3?gbPopupPrefs.urgent:gbPopupPrefs.market&&!quiet));
  if(!quiet&&gbPopupPrefs.screen_context&&gbPopupPrefs.analysis){
   const divergence=gbCurrentDivergence(m);
   if(divergence&&!gbAlertIgnored.has(divergence.key))rows.push(divergence);
   else if(!divergence&&gbAlertContext?.member===mkey&&!gbAlertIgnored.has(gbAlertContext.key))rows.push(gbAlertContext);
  }
  candidate=rows.sort((a,b)=>b.priority-a.priority||(b.recorded||'').localeCompare(a.recorded||''))[0]||null;
 }
 if(gbShownAlert?.key!==candidate?.key){
  $('gbAlertActions').hidden=true;$('gbAlertPreview').setAttribute('aria-expanded','false');
 }
 gbShownAlert=candidate;host.hidden=!candidate;
 if(!candidate){$('gbAlertText').textContent='';return;}
 const value=(candidate.priority===3?'Urgent · ':'')+candidate.title;
 if($('gbAlertText').textContent!==value)$('gbAlertText').textContent=value;
 host.dataset.urgent=String(candidate.priority===3);
}
function gbPopupLoadSettings(){
 if(!$('gbPopupSettings')?.addEventListener||$('workspace').hidden)return;
 const gen=epoch,rev=++gbAlertRevision;
 const status=$('gbPopupSettingsStatus');
 status.textContent='Loading your GB AI settings…';
 void api('/api/workspace/gb-ai/popup-settings',{}).then(r=>{
  if(gen!==epoch||rev!==gbAlertRevision||$('workspace').hidden)return;
  gbPopupUseSettings(r);status.textContent='Saved for this account.';
 }).catch(e=>{if(gen===epoch&&rev===gbAlertRevision){status.textContent='GB AI settings unavailable.';}});
}
function gbPopupUseSettings(r){
 if(!r||r.execution_eligible!==false||r.critical_inbox_unchanged!==true||
    !r.settings||!gbPopupFields.every(k=>typeof r.settings[k]==='boolean'))throw Error('invalid popup settings');
 const q=r.quiet_hours;
 if(q&&(![q.start_minute,q.end_minute].every(x=>Number.isInteger(x)&&x>=0&&x<1440)||q.start_minute===q.end_minute))throw Error('invalid quiet hours');
 gbPopupPrefs=r.settings;gbPopupQuiet=q;
 const form=$('gbPopupSettings');
 for(const k of gbPopupFields)form.elements[k].checked=gbPopupPrefs[k];
 form.querySelector('fieldset').disabled=false;
 if(gbPopupPrefs.screen_context&&typeof researchData==='object'&&researchData)gbPopupUseContext(researchData);
 gbPopupRenderAlert();
}
function gbWirePopupNotices(){
 const host=$('gbPopupAlert'),settings=$('gbPopupSettings');if(!host?.addEventListener||!settings?.addEventListener)return;
 $('gbAlertPreview').onclick=()=>{if(!gbShownAlert)return;const actions=$('gbAlertActions');actions.hidden=!actions.hidden;
  $('gbAlertPreview').setAttribute('aria-expanded',String(!actions.hidden));};
 $('gbAlertIgnore').onclick=()=>{if(!gbShownAlert)return;gbPopupRememberIgnored(gbShownAlert.key);gbPopupRenderAlert();};
 $('gbAlertChat').onclick=()=>openGB();
 $('gbAlertSee').onclick=()=>{
  gbPopupRenderAlert();const item=gbShownAlert;if(!item)return;
  gbPopupRememberIgnored(item.key);
  if(item.report){
   const member=gbPopupContextMember();
   if(!member)return;
   gbOpenInstrumentEvidence(member,item.report,out=>{
    out.append(node('h4',item.title),node('p',item.note));
    labTable(out,['Evidence','Value'],item.details);
    out.append(node('p','Confidence: এই নিয়মের জন্য calibrated নয়। Accuracy: আলাদা পরীক্ষার ফল পাওয়া যায়নি।'));
   });
   return;
  }
  openGB();
  const out=$('gbResult');out.replaceChildren(node('h3',item.title),node('p',item.note));
  labTable(out,['Evidence','Value'],item.details);out.scrollIntoView({block:'nearest'});
 };
 settings.onsubmit=async e=>{
  e.preventDefault();if(!gbPopupPrefs||$('workspace').hidden)return;
  const gen=epoch,rev=++gbAlertRevision,f=settings.querySelector('fieldset');
  const raw=Object.fromEntries(gbPopupFields.map(key=>[key,settings.elements[key].checked]));
  f.disabled=true;
  try{const r=await api('/api/workspace/gb-ai/popup-settings-save',raw);if(gen!==epoch||rev!==gbAlertRevision)return;
   gbPopupUseSettings(r);$('gbPopupSettingsStatus').textContent='Saved for this account.';
  }catch(e){if(gen===epoch&&rev===gbAlertRevision){f.disabled=false;$('gbPopupSettingsStatus').textContent='Save failed. Previous settings are still in effect.';}}
 };
 $('gbPopupPositionReset').onclick=()=>{
  gbChatPosition=null;for(const key of ['left','right','top','bottom'])gbChatPanel.style.removeProperty(key);gbChatFit();
 };
}

""" + CHAT_CORE_JS + r"""
function closeGBChat(){
 const target=gbChatReturnFocus;
 resetGB();gbPopupRenderAlert();
 if(target?.isConnected&&!$('workspace').hidden&&target.getClientRects().length)target.focus({preventScroll:true});
}
if(typeof window!=='undefined'&&gbChatPanel?.addEventListener){
 gbWireChatMovement();gbWirePopupNotices();
 gbChatPanel.addEventListener('keydown',e=>{
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeGBChat();}
 });
 $('gbLauncher').setAttribute('aria-controls','gbPanel');
 $('gbLauncher').setAttribute('aria-expanded','false');
}
function resetGB(){
 gbChatSession();gbChatPointer=null;$('gbLauncher').setAttribute('aria-expanded','false');
 gbContextMode='instrument';gbRevision++;gbJournalRevision++;gbScoreRequest++;gbHistoryClear();$('gbHistory').open=false;gbResetVision();gbResetOptions();gbResetCopilot();gbResetBlind();stopScoreTimer();$('gbAutoScore').checked=false;$('gbScorecardResult').replaceChildren();$('gbJournalResult').replaceChildren();$('gbSaveAnalysis').disabled=true;clearGBValidation();$('gbPanel').hidden=true;$('gbForm').reset();$('gbResult').replaceChildren();$('gbContext').textContent='';$('gbSubmit').disabled=false;
}
function openGB(){
 if($('workspace').hidden)return;
 gbChatSession();const trigger=document.activeElement;
 resetGB();$('gbPanel').hidden=false;
 if(!gbChatPanel.contains(trigger))gbChatReturnFocus=trigger;
 $('gbLauncher').setAttribute('aria-expanded','true');
 gbPopupRenderAlert();gbChatFit();
 const c=instrumentSelection;
 $('gbSaveAnalysis').disabled=!c;
 $('gbContext').textContent=c?'Instrument: '+c.exchange+' '+c.symbol:'Use an exact exchange:symbol';
 $('gbCommand').value='';
 gbChatThread.scrollTop=gbChatThread.scrollHeight;
 $('gbCommand').focus({preventScroll:true});
}
$('gbLauncher').onclick=openGB;
$('gbResearchOpen').onclick=openGB;
$('gbBacktestOpen').onclick=()=>{openGB();$('gbCommand').value='Hey GB backtest';$('gbForm').requestSubmit();};
$('gbClose').onclick=closeGBChat;
for(const [hook,id,label,task] of [
 ['advancedBack','gbFromChart','GB AI · Chart research','structure'],
 ['tradingStart','gbFromTrading','GB AI · Strategy research','backtest']]){
 const host=$(hook);
 if(host?.parentElement&&!$(id)){
  const button=node('button',label);button.type='button';button.id=id;
  button.onclick=()=>{
   openGB();$('gbCommand').value='Hey GB '+task;
   if(hook==='tradingStart'){
    gbContextMode='strategy';$('gbSaveAnalysis').disabled=true;
    const selected=$('tradingTemplate')?.selectedOptions?.[0];
    $('gbContext').textContent=selected?.value?'Selected revision: '+selected.textContent+
      ' · Research only. Enter an exact NSE/BSE symbol. Strategy unchanged; no run.':
      'Research only. Enter an exact NSE/BSE symbol. No revision selected.';
   }
  };
  host.after(button);
 }
}
for(const [id,task] of [['gbHelp','help'],['gbResearch','research'],['gbRisk','risk'],['gbBacktest','backtest'],['gbWalkforward','walkforward'],['gbRegime','regime'],['gbStructure','structure'],['gbLevels','levels'],['gbGaps','gaps']])$(id).onclick=()=>{$('gbCommand').value='Hey GB '+task;$('gbForm').requestSubmit();};
$('gbThroughDay').oninput=()=>{
 $('gbSaveAnalysis').disabled=gbContextMode==='strategy'||!instrumentSelection||!!$('gbThroughDay').value;
 $('gbCommand').oninput();
};
$('gbCommand').oninput=()=>{gbRevision++;clearGBValidation();$('gbResult').replaceChildren();$('gbSubmit').disabled=false;};
$('gbForm').onsubmit=async e=>{
 e.preventDefault();if($('workspace').hidden||$('gbPanel').hidden)return;
 const gen=epoch,rev=++gbRevision,mode=gbContextMode;
 const context=mode==='instrument'&&instrumentSelection?{...instrumentSelection}:null;
 const active=()=>gen===epoch&&rev===gbRevision&&mode===gbContextMode&&!$('gbPanel').hidden&&!$('workspace').hidden&&
  (mode==='strategy'||gbInstrumentKey(context)===gbInstrumentKey(instrumentSelection));
 clearGBValidation();$('gbSubmit').disabled=true;$('gbResult').textContent='Loading stored evidence…';
 try{
  const query={command:$('gbCommand').value.trim(),context};
  if(!query.command){$('gbResult').textContent='Enter a research command.';return;}
  gbChatBubble('user',query.command);
  if($('gbThroughDay').value)query.through_day=$('gbThroughDay').value;
  const remember=$('gbRemember').checked,explain=$('gbExplain').checked;
  $('gbRemember').checked=false;$('gbExplain').checked=false;
  const scope=gbCommandScope(query);
  if(scope.task==='swing_review'){const host=$('gbResult');host.replaceChildren();gbShowChartSwingReview(host);return;}
  if(scope.task==='news')delete query.through_day;
  const route=remember||explain||['levels','gaps'].includes(scope.task)?'/api/workspace/gb-ai/query':'/api/workspace/gb-ai/command';
  const turn=remember?crypto.randomUUID():null;
  const r=await api(route,{...query,...(remember?{remember_turn:turn}:{}),...(explain?{explain:true}:{})});
  if(!active())return;
  gbCheckReply(r,query);
  if(remember&&(r.memory?.state!=='saved'||r.memory?.turn_id!==turn))throw Error('Private history save not confirmed');
  const result=$('gbResult');result.replaceChildren(node('p',r.message));
  if(remember){
   if($('gbHistory').open)gbHistoryClear();
   result.append(node('p','Saved to your private history.'));
  }
  if(explain){
   const m=r.model_review;
   if(m?.state==='selected_evidence'&&Array.isArray(m.items)&&m.items.length<=3&&
      m.items.every(x=>r.evidence.some(v=>x.label===v.label&&x.value===String(v.value)))){
    result.append(node('h3','Evidence selected by the local model'));
    const list=node('ul','');for(const item of m.items)list.append(node('li',item.label+': '+item.value));result.append(list);
   }else{
    const states={not_configured:'Local model not configured.',no_evidence:'No verified evidence to review.',
     busy:'Local model busy.',unavailable:'Local model did not respond.',invalid_configuration:'Invalid local model configuration.',
     invalid_response:'Local model returned invalid citations.'};
    result.append(node('p',states[m?.state]||'Local model review unavailable.'));
   }
  }
  if(r.instrument)result.append(node('p',r.instrument.exchange+' '+r.instrument.symbol));
  if(r.task==='news')gbAppendNews(result,r);
  if(r.source)result.append(node('p','Source: '+r.source+' · As of: '+(r.as_of||'Unavailable')));
  if(r.through_day)result.append(node('p','Stored observations through '+r.through_day+' (IST). Later revisions excluded.'));
  if(r.fetched_at)result.append(node('p','Fetched: '+r.fetched_at));
  if(r.evidence.length){const list=node('ul','');for(const v of r.evidence)list.append(node('li',v.label+': '+(v.value??'Unavailable')));result.append(list);}
  if(r.rule_analysis)result.append(node('p','Historical rule (not an order): '+r.rule_analysis.signal+' · ER14 '+r.rule_analysis.efficiency_ratio14+' · '+r.rule_analysis.as_of));
  gbDrawLevelsAndGaps(result,r);
  if(r.quant_features){
   result.append(node('h3','Quant X-Ray'),node('p','Historical, non-annualized statistics. No significance or trade recommendation implied.'));
   const fields=[['variance_ratio5_60','5-step variance ratio (60 returns)'],['trend90_r2','Log trend R² (90 observations)'],['trend90_log_slope_pct','Log trend slope % per observation (90 observations)'],['true_range_ratio10_50','True range mean ratio 10/50'],['contracting_ranges30','Three consecutive 10-observation ranges contracting'],['downside_deviation60_pct','Downside deviation % (60 returns, zero target)']];
   const grid=node('div','');grid.className='research-grid';
   for(const [key,label] of fields){const box=node('div','');box.className='research-metric';const value=r.quant_features[key];box.append(node('span',label),node('strong',value===true?'Yes':value===false?'No':value??'Unavailable'));grid.append(box);}
   result.append(grid);
  }
  if(r.regime_analysis){
   const v=r.regime_analysis,q=v.quality;
   if(v.scope!=='instrument_only'||v.live!==false||v.execution_eligible!==false)throw Error('Invalid regime scope');
   result.append(node('h3','Instrument Regime'),node('p',v.regime??'Insufficient history · minimum 120 observations'),node('p','Sample: '+q.observations+' / '+v.history_cap+' observations · '+(q.first_day??'Unavailable')+' to '+(q.last_day??'Unavailable')));
   const grid=node('div','');grid.className='research-grid';
   const fields=[['Calendar age (days)',q.calendar_age_days],['Gaps > 7 calendar days',q.gaps_over_7_calendar_days],['Close moves ≥ 20%',q.close_jumps_ge_20_pct],['Missing volume',q.missing_volume],['Zero volume',q.zero_volume]];
   if(v.metrics){const m=v.metrics;fields.push(['MA window (observations)',m.ma_window],['Above MA',m.above_ma?'Yes':'No'],['MA',m.ma],['Shifted SMA50 change %',m.slope50_pct],['20-return log volatility %',m.log_vol20_pct],['Median log volatility %',m.log_vol_median_pct],['70th percentile log volatility %',m.log_vol_p70_pct],['Sample peak drawdown %',m.drawdown_from_sample_peak_pct]);}
   for(const [label,value] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);}
   result.append(node('h4','Historical Data Quality Audit'),node('p',q.review_required?'Review flags present. Check the source.':'No configured flags in this sample. Completeness unverified.'),grid);
   for(const warning of v.limitations)result.append(node('p',warning));
  }
  if(r.structure_analysis){
   const v=r.structure_analysis,m=v.metrics;
   result.append(node('h3','Liquidity & Mean Reversion'),node('p','Sample: '+v.observations+' stored observations'));
   if(v.version==='v5_structure_v2'||v.observation_receipt_version===2)result.append(node('p','Observation SHA-256 '+v.observation_sha256));
   const grid=node('div','');grid.className='research-grid';
   const fields=[['Amihud proxy (×10⁹, 60 returns)',m.amihud60_scaled],['Mean close × volume proxy (60)',m.mean_turnover_proxy60],['Volume mean ratio 5/50',m.volume_ratio5_50],['OU regression beta (60)',m.ou_beta60],['Fitted half-life (observations)',m.ou_half_life_observations],['Log EMA50 deviation',m.ema50_log_deviation],['Centered deviation z-score',m.ema50_deviation_z]];
   for(const [label,value] of fields){const box=node('div','');box.className='research-metric';box.append(node('span',label),node('strong',value??'Unavailable'));grid.append(box);}
   result.append(grid,node('p',v.quality.review_required?'Data quality review flags present.':'Session coverage and corporate actions not verified.'));
   for(const warning of v.limitations)result.append(node('p',warning));
  }
  if(r.validation)drawGBValidation(r.validation);
  if(r.walkforward)drawGBWalkforward(r.walkforward);
  for(const warning of r.limitations||[])result.append(node('p',warning));
  if(r.task==='help'||r.task==='unsupported'){const list=node('ul','');for(const cmd of r.commands)list.append(node('li',cmd));result.append(list);}
  gbChatBubble('assistant',r.message);
 }catch(e){if(active()){clearGBValidation();$('gbResult').textContent=e.message;gbChatBubble('assistant',e.message);}}
 finally{if(gen===epoch&&rev===gbRevision)$('gbSubmit').disabled=false;}
};
"""
