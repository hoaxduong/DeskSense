"""Fall alert flow: ask the person first, then alert relatives until someone answers. Pure.

    detected ─► CHECKING ── "Tôi ổn" ──────────────────────────────► RESOLVED (ok)
                   │ no answer within `check_for`
                   ▼
                ALERTING ── relative: "Đang đến" ─► ACKNOWLEDGED ── "Đã giúp" ─► RESOLVED (helped)
                   │  └─ no one answers: notify again every `renotify_every`, up to `max_rounds`
                   └─ "Tôi ổn" / "Đã giúp" ─────────────────────────────────────► RESOLVED

Relatives are notified in-app (simulated): every message lands in `alert.notifications`, which
the dashboard shows as the relative's phone. A real channel (SMS, Zalo…) would plug in where
`_notify` appends.
"""

from __future__ import annotations

import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any


class FallStatus(StrEnum):
    CHECKING = "checking"  # asking the person, countdown running
    ALERTING = "alerting"  # relatives notified, waiting for one of them
    ACKNOWLEDGED = "acknowledged"  # a relative is on the way
    RESOLVED = "resolved"


class FallOutcome(StrEnum):
    OK = "ok"  # the person answered "Tôi ổn"
    HELPED = "helped"  # a relative came and helped


class FallAction(StrEnum):
    OK = "ok"  # the person: "Tôi ổn"
    ACKNOWLEDGE = "acknowledge"  # a relative: "Đang đến"
    RESOLVE = "resolve"  # a relative: "Đã giúp, ổn rồi"


ACTIVE = (FallStatus.CHECKING, FallStatus.ALERTING, FallStatus.ACKNOWLEDGED)


class FallAlertNotActiveError(Exception):
    """No such alert, or it is already resolved."""


class FallActionNotAllowedError(Exception):
    """The action does not fit the alert's current status (e.g. acknowledge while checking)."""


@dataclass(slots=True)
class Notification:
    at: datetime
    to: str
    text: str
    kind: str  # "alert" | "repeat" | "update" | "all_clear"


@dataclass(slots=True)
class FallAlert:
    detected_at: datetime
    device_id: str
    confidence: float
    peak: float
    check_until: datetime
    status: FallStatus = FallStatus.CHECKING
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    alerted_at: datetime | None = None
    rounds: int = 0  # notification rounds sent to relatives
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None
    resolved_at: datetime | None = None
    outcome: FallOutcome | None = None
    notifications: list[Notification] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return self.status in ACTIVE


@dataclass(frozen=True, slots=True)
class FallPolicy:
    check_for: timedelta = timedelta(seconds=30)
    renotify_every: timedelta = timedelta(seconds=60)
    max_rounds: int = 3
    history_size: int = 20


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


class FallMonitor:
    def __init__(self, contacts: list[str], policy: FallPolicy | None = None) -> None:
        self.contacts = contacts or ["Người thân"]
        self.policy = policy or FallPolicy()
        self.history: deque[FallAlert] = deque(maxlen=self.policy.history_size)

    @property
    def current(self) -> FallAlert | None:
        """The newest alert, resolved or not."""
        return self.history[0] if self.history else None

    @property
    def active(self) -> FallAlert | None:
        cur = self.current
        return cur if cur is not None and cur.active else None

    # ---- inputs ----------------------------------------------------------------------
    def detect(
        self, device_id: str, at: datetime, confidence: float, peak: float, now: datetime
    ) -> FallAlert | None:
        """A fall was detected. Returns the new alert, or None if one is already open."""
        if self.active is not None:
            return None
        alert = FallAlert(
            detected_at=at,
            device_id=device_id,
            confidence=confidence,
            peak=peak,
            check_until=now + self.policy.check_for,
        )
        self.history.appendleft(alert)
        return alert

    def tick(self, now: datetime) -> bool:
        """Advance timers. Returns True if the alert changed."""
        alert = self.active
        if alert is None:
            return False
        p = self.policy
        if alert.status is FallStatus.CHECKING and now >= alert.check_until:
            alert.status, alert.alerted_at = FallStatus.ALERTING, now
            secs = round(p.check_for.total_seconds())
            self._notify(
                alert,
                now,
                "alert",
                f"⚠️ DeskSense phát hiện có thể đã có người ngã trong phòng (độ tin cậy "
                f"{_pct(alert.confidence)}). Không có phản hồi sau {secs} giây. "
                "Hãy gọi điện hoặc đến kiểm tra ngay.",
            )
            return True
        if (
            alert.status is FallStatus.ALERTING
            and alert.alerted_at is not None
            and alert.rounds < p.max_rounds
            and now >= alert.alerted_at + p.renotify_every * alert.rounds
        ):
            self._notify(
                alert,
                now,
                "repeat",
                f"🔁 Nhắc lại lần {alert.rounds + 1}: chưa ai xác nhận. Người trong phòng vẫn "
                "nằm yên, chưa phản hồi.",
            )
            return True
        return False

    def respond(
        self, alert_id: str, action: FallAction, now: datetime, by: str | None = None
    ) -> FallAlert:
        alert = self.active
        if alert is None or alert.id != alert_id:
            raise FallAlertNotActiveError(alert_id)
        st = alert.status
        if action is FallAction.OK:
            if st is FallStatus.ALERTING or st is FallStatus.ACKNOWLEDGED:
                self._notify(
                    alert, now, "all_clear", "✅ Đã ổn: người trong phòng xác nhận không sao."
                )
            self._resolve(alert, FallOutcome.OK, now)
        elif action is FallAction.ACKNOWLEDGE:
            if st is not FallStatus.ALERTING:
                raise FallActionNotAllowedError(f"{action} while {st}")
            who = by or self.contacts[0]
            alert.status = FallStatus.ACKNOWLEDGED
            alert.acknowledged_at, alert.acknowledged_by = now, who
            self._notify(alert, now, "update", f"🏃 {who} đã nhận tin và đang đến.", skip=who)
        else:  # RESOLVE
            if st is FallStatus.CHECKING:
                raise FallActionNotAllowedError(f"{action} while {st}")
            who = by or alert.acknowledged_by or self.contacts[0]
            self._notify(alert, now, "all_clear", f"✅ {who} đã đến giúp, mọi người yên tâm.")
            self._resolve(alert, FallOutcome.HELPED, now)
        return alert

    # ---- internals ---------------------------------------------------------------------
    def _notify(
        self, alert: FallAlert, now: datetime, kind: str, text: str, skip: str | None = None
    ) -> None:
        for contact in self.contacts:
            if contact != skip:
                alert.notifications.append(Notification(now, contact, text, kind))
        if kind in ("alert", "repeat"):
            alert.rounds += 1

    @staticmethod
    def _resolve(alert: FallAlert, outcome: FallOutcome, now: datetime) -> None:
        alert.status, alert.outcome, alert.resolved_at = FallStatus.RESOLVED, outcome, now

    # ---- persistence -----------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        def enc(a: FallAlert) -> dict[str, Any]:
            d = asdict(a)
            for k, v in d.items():
                if isinstance(v, datetime):
                    d[k] = v.isoformat()
            d["notifications"] = [{**asdict(n), "at": n.at.isoformat()} for n in a.notifications]
            return d

        return {"alerts": [enc(a) for a in self.history]}

    def restore(self, snapshot: dict[str, Any] | None) -> None:
        if not snapshot:
            return

        def dt(v: Any) -> datetime | None:
            return datetime.fromisoformat(v) if isinstance(v, str) else None

        alerts: list[FallAlert] = []
        for d in snapshot.get("alerts", []):
            try:
                alerts.append(
                    FallAlert(
                        detected_at=datetime.fromisoformat(d["detected_at"]),
                        device_id=d["device_id"],
                        confidence=float(d["confidence"]),
                        peak=float(d["peak"]),
                        check_until=datetime.fromisoformat(d["check_until"]),
                        status=FallStatus(d["status"]),
                        id=d["id"],
                        alerted_at=dt(d.get("alerted_at")),
                        rounds=int(d.get("rounds", 0)),
                        acknowledged_at=dt(d.get("acknowledged_at")),
                        acknowledged_by=d.get("acknowledged_by"),
                        resolved_at=dt(d.get("resolved_at")),
                        outcome=FallOutcome(d["outcome"]) if d.get("outcome") else None,
                        notifications=[
                            Notification(
                                datetime.fromisoformat(n["at"]), n["to"], n["text"], n["kind"]
                            )
                            for n in d.get("notifications", [])
                        ],
                    )
                )
            except (KeyError, ValueError, TypeError):
                continue  # a malformed entry must not block startup
        self.history = deque(alerts, maxlen=self.policy.history_size)
