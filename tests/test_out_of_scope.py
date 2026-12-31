"""Off-topic turns must leave intake available for the next civic report."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from test_api import client as client
from test_api import draft, intent
from test_chat_i18n import chat_events, last_delta, session

from services.api.app import chat, i18n, telemetry
from services.api.app.db import Audit, sessions
from services.api.app.importer import activate
from services.api.app.scope import is_out_of_scope

SHOP = "i need to buy new book"
MARS = "what is the distance to mars"
MR = "मला पुस्तक विकत घ्यायचे आहे"
HI = "मुझे नई किताब खरीदनी है"


@pytest.mark.parametrize(
    "text",
    [
        SHOP,
        "buy shoes online",
        "tell me a joke",
        "write python code for sorting",
        "recipe for biryani",
        MR,
        HI,
        "good morning",
        "how are you?",
        "order pizza",
        "amazon refund",
        "best phone under 20000",
        "solve 2+2",
        "fix my react bug",
        "who is the prime minister",
        "कविता लिहा",
        "चुटकुला सुनाओ",
    ],
)
def test_unrelated(text):
    assert is_out_of_scope(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "  ",
        "?!",
        "pothole on road",
        "water leak in Nanded",
        "need to buy water tank because supply stopped",
        "street light broken",
        "garbage not collected",
        "१२",
        "zxqv plmok Nanded normal 2 people odd problem",
        "Mahur news",
        "CR-0123456789ABCDEF",
        "buy shoes CR-0123456789ABCDEF",
        "buy shoes in Nanded",
        "buy shoes in नांदेड",
        "report a problem",
        "पानी खरीदनी है",
        "buy paani",
        "पाणी विकत घ्यायचे आहे",
        MARS,
    ],
)
def test_keep_civic_and_ambiguous(text):
    assert not is_out_of_scope(text, {"Nanded", "Mahur"})


@pytest.fixture
def providers(monkeypatch):
    first = AsyncMock(return_value=chat.OUT_OF_SCOPE)
    second = AsyncMock(return_value=None)
    monkeypatch.setenv("CHAT_LLM_PHRASING", "off")
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    monkeypatch.setenv("CMD_API_KEY", "test")
    monkeypatch.setenv("ORCH_LLM_URL", "https://llm.example.test/chat")
    monkeypatch.setattr(chat, "sarvam_classify", first)
    monkeypatch.setattr(chat, "commandcode_classify", second)
    return first, second


@pytest.mark.parametrize("text,lang", [(SHOP, "en"), (MR, "mr"), (HI, "hi")])
async def test_redirect(client, providers, monkeypatch, text, lang):
    export = AsyncMock()
    monkeypatch.setattr(telemetry, "export_intake", export)
    cid, snap = await session(client, text)
    assert snap["out_of_scope"] is True
    assert not {"category", "missing", "description"} & snap["draft"].keys()
    events = await chat_events(client, cid)
    assert not any(e["kind"] == "draft" for e in events)
    assert [e["payload"] for e in events if e["kind"] == "message.delta"] == [
        dict(mode="out_of_scope", lang=lang, text=i18n.t("out_of_scope", lang))
    ]
    for provider in providers:
        provider.assert_not_awaited()
    export.assert_awaited_once_with(
        trace=cid,
        chat=cid,
        model="scope-v1",
        confidence=None,
        reason="out_of_scope",
        language=lang,
        category="",
        zone="",
        missing=[],
    )
    async with sessions() as db:
        audit = await db.scalar(
            select(Audit).where(Audit.trace == cid, Audit.actor == "AI_SYSTEM")
        )
        assert audit.decision["reason"] == "out_of_scope"


async def test_next_civic_message(client):
    await activate(Path("Datasets"), seed=True)
    cid, snap = await session(client, SHOP)
    assert snap["out_of_scope"]
    text = "pothole near bus stand in Nanded"
    r = await client.post(
        f"intake/sessions/{cid}/messages", json=dict(text=text, version=snap["version"])
    )
    assert r.status_code == 200
    data = r.json()["draft"]
    assert (data["description"], data["category"], data["zone"]) == (
        text,
        "C001",
        "Nanded",
    )


async def test_sentinel_stops_fallback(client, providers):
    first, second = providers
    cid, snap = await session(client, MARS)
    first.assert_awaited_once()
    second.assert_not_awaited()
    assert snap["out_of_scope"] and chat.OUT_OF_SCOPE not in str(snap)
    assert (await last_delta(client, cid))["payload"]["mode"] == "out_of_scope"


@pytest.mark.parametrize("failure", [None, TimeoutError()])
async def test_unavailable_providers(client, providers, failure):
    first, second = providers
    first.return_value = None
    first.side_effect = failure
    cid, snap = await session(client, MARS)
    second.assert_awaited_once()
    assert not snap.get("out_of_scope")
    assert (await last_delta(client, cid))["payload"]["text"] == i18n.t(
        "ask_category", "en"
    )


@pytest.mark.parametrize(
    "text,extra",
    [
        ("१२", {}),
        ("12345", {}),
        ("buy shoes in Central", {}),
        ("buy shoes", {"smart": "voice"}),
        ("buy shoes", {"smart": "photo"}),
        ("buy shoes because of a problem", {}),
    ],
)
async def test_protected_turns_ignore_sentinel(client, providers, text, extra):
    _, snap = await session(client, text, **extra)
    assert not snap.get("out_of_scope")
    assert chat.OUT_OF_SCOPE not in str(snap)


@pytest.mark.parametrize("initial", ["No water", "report a problem"])
async def test_active_draft(client, providers, initial):
    cid, snap = await session(client, initial)
    r = await client.post(
        f"intake/sessions/{cid}/messages", json=dict(text=SHOP, version=snap["version"])
    )
    assert r.status_code == 200
    result = r.json()
    assert not result.get("out_of_scope") and chat.OUT_OF_SCOPE not in r.text
    if initial == "No water":
        assert result["draft"]["description"] == initial
        assert result["draft"]["category"] == "water"
    else:
        assert "category" in result["draft"]["missing"]


@pytest.mark.parametrize("prefix", ["my phone", "threat"])
async def test_mask_before_scope(client, prefix):
    cid, snap = await session(client, f"{prefix} 9876543210 {SHOP}")
    events = await chat_events(client, cid)
    assert "9876543210" not in str((events, snap))
    assert "[PHONE_1]" in str(events)
    if prefix == "threat":
        assert not snap.get("out_of_scope")


async def test_submitted_case_conflict(client):
    path = await draft(client)
    assert (await client.post(path + "confirm", json=intent())).status_code == 200
    r = await client.post(path + "messages", json=dict(text=SHOP, version=1))
    assert r.status_code == 409
    assert "start a new chat" in r.text


@pytest.mark.parametrize("lang", ["en", "mr", "hi"])
async def test_redirect_examples_work(client, lang):
    import re

    await activate(Path("Datasets"), seed=True)
    report, news, issues = re.findall("“([^”]+)”", i18n.t("out_of_scope", lang))
    _, snap = await session(client, report)
    assert snap["draft"]["zone"] == "Nanded"
    assert snap["draft"]["category"] == "C001"
    for text, mode in [(news, "news"), (issues, "issues")]:
        cid, _ = await session(client, text)
        assert (await last_delta(client, cid))["payload"]["mode"] == mode


async def test_pinned_report(client, providers):
    await activate(Path("Datasets"), seed=True)
    _, snap = await session(client, SHOP, lat=19.16023, lon=77.31497)
    assert not snap.get("out_of_scope") and chat.OUT_OF_SCOPE not in str(snap)
    assert snap["draft"]["zone"] == "Nanded"


async def test_second_classifier_sentinel(client, providers):
    first, second = providers
    first.return_value = None
    second.return_value = chat.OUT_OF_SCOPE
    _, snap = await session(client, MARS)
    assert snap["out_of_scope"] and chat.OUT_OF_SCOPE not in str(snap)


async def test_local_sentinel(client, providers, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM", "test")
    monkeypatch.setattr(chat, "provider", AsyncMock(return_value=chat.OUT_OF_SCOPE))
    _, snap = await session(client, MARS)
    assert snap["out_of_scope"] and chat.OUT_OF_SCOPE not in str(snap)
    for provider in providers:
        provider.assert_not_awaited()
