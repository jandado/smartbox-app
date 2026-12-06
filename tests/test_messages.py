"""Redaction keeps the structured view and the copied raw text in agreement."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from smartbox_app.messages import (
    REDACTED,
    Frame,
    identity_digest,
    is_write_action,
    redact,
    summarize,
)

SERIAL = "SN1234567890"
NODE_UID = "003E003F0D47373436363733"


def _digest(value: object) -> str:
    return identity_digest(value)


def test_short_device_ids_stay_readable() -> None:
    assert redact({"serial_id": "17"})["serial_id"] == "17"
    assert redact({"serial_id": 17})["serial_id"] == 17
    assert redact({"x-serialid": 17})["x-serialid"] == 17
    assert json.loads(redact('{"serial_id": "17"}'))["serial_id"] == "17"


def test_long_device_serials_are_hashed_in_mappings_and_json_text() -> None:
    payload = {"serial_id": SERIAL, "value": 1}
    structured = redact(payload)
    assert structured["serial_id"] == _digest(SERIAL)
    assert structured["value"] == 1
    assert json.loads(redact(json.dumps(payload))) == structured


def test_node_uid_is_hashed_in_mappings_and_json_text() -> None:
    payload = {"uid": NODE_UID, "pid": "081c"}
    structured = redact(payload)
    assert structured["uid"] == _digest(NODE_UID)
    assert structured["pid"] == "081c"
    assert json.loads(redact(json.dumps(payload))) == structured


def test_short_account_identifiers_are_still_hashed() -> None:
    assert redact({"account": "bob"})["account"] == _digest("bob")
    assert redact({"username": "bob"})["username"] == _digest("bob")
    assert json.loads(redact('{"account": "bob"}'))["account"] == _digest("bob")


def test_redaction_is_idempotent() -> None:
    once = redact({"uid": NODE_UID, "serial_id": SERIAL, "account": "bob"})
    assert redact(once) == once
    assert redact(json.dumps(once)) == json.dumps(once)


def test_secrets_are_masked_in_mappings_and_json_text() -> None:
    payload = {"access_token": "abc", "password": "hunter2", "value": 1}
    structured = redact(payload)
    assert structured["access_token"] == REDACTED
    assert structured["password"] == REDACTED
    assert json.loads(redact(json.dumps(payload))) == structured


def test_empty_identity_values_stay_empty() -> None:
    assert redact({"serial_id": None})["serial_id"] is None
    assert json.loads(redact('{"serial_id": ""}'))["serial_id"] == ""


def _frame(seq: int, direction: str, action: str | None) -> Frame:
    return Frame(
        seq=seq,
        ts=datetime.now(UTC),
        direction=direction,
        kind="exchange",
        action=action,
    )


def test_write_classification_uses_the_client_method() -> None:
    assert is_write_action("set_power_limit") is True
    assert is_write_action("post") is True
    assert is_write_action("get_node_status") is False
    assert is_write_action(None) is False


def test_summary_counts_writes_beside_outbound_reads() -> None:
    summary = summarize(
        [
            _frame(1, "out", "get_node_status"),
            _frame(2, "out", "set_power_limit"),
            _frame(3, "in", None),
        ]
    )
    assert summary.frames == 3
    assert summary.outbound == 2
    assert summary.inbound == 1
    assert summary.writes == 1


def test_exchange_frame_raw_and_body_redact_identically() -> None:
    response = [{"devs": [{"serial_id": SERIAL}]}]
    body = {
        "method": "get_grouped_devices",
        "path": "get_grouped_devices",
        "request": [],
        "response": response,
        "error": None,
        "ms": 10.0,
    }
    frame = Frame(
        seq=1,
        ts=datetime.now(UTC),
        direction="out",
        kind="exchange",
        channel="rest",
        body=body,
        raw=json.dumps(body),
    )
    record = frame.to_record()
    expected = _digest(SERIAL)
    assert record["body"]["response"][0]["devs"][0]["serial_id"] == expected
    assert json.loads(record["raw"])["response"][0]["devs"][0]["serial_id"] == expected
