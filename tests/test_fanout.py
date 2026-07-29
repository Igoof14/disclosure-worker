"""Юнит-тесты разворота алерта на получателей. Без БД и без Cloud Tasks."""

import pytest

from service.common.schemas import RiskLevel
from service.handlers.base import PendingAlert
from service.notifications.fanout import AlertDispatcher
from service.notifications.queue import UserNotificationTask
from service.notifications.recipients import MatchedBond, Recipient
from service.notifications.scope import AlertScope


class FakeQueue:
    """Собирает задачи вместо постановки в Cloud Tasks."""

    def __init__(self, fail_for: set[int] | None = None) -> None:
        self.submitted: list[UserNotificationTask] = []
        self._fail_for = fail_for or set()

    async def submit(self, task: UserNotificationTask) -> None:
        if task.telegram_id in self._fail_for:
            raise RuntimeError("Cloud Tasks недоступен")
        self.submitted.append(task)


def make_alert(risk_level: RiskLevel = RiskLevel.HIGH) -> PendingAlert:
    """Алерт, каким его отдаёт `alerting.emit_signal`."""
    return PendingAlert(
        alert_key="msg-1",
        outbox_id=1,
        risk_level=risk_level,
        issuer_inn="7701234567",
        isins=["RU000A108EF8"],
        payload={
            "alert_key": "msg-1",
            "risk_signal_id": 7,
            "source_type": "circumstance",
            "issuer_inn": "7701234567",
            "issuer_name": "ООО «Эмитент»",
            "risk_level": risk_level.value,
            "signal_type": "bankruptcy_filing",
            "summary": "Подано заявление о банкротстве",
            "event_date": "2026-07-20",
        },
    )


def dispatcher(queue: FakeQueue) -> AlertDispatcher:
    """Диспетчер без фабрики сессий: тесты не ходят в БД."""
    return AlertDispatcher(session_factory=None, queue=queue)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("min_risk_level", "wanted"),
    [("low", True), ("medium", True), ("high", True), ("critical", False)],
)
def test_personal_threshold_filters_recipient(min_risk_level: str, wanted: bool) -> None:
    alert = make_alert(RiskLevel.HIGH)
    recipient = Recipient(telegram_id=1, min_risk_level=min_risk_level)

    assert dispatcher(FakeQueue())._wants(alert, recipient) is wanted


def test_unknown_threshold_falls_back_to_service_default() -> None:
    """Значение хранит чужой сервис — мусор в колонке не должен ронять рассылку."""
    alert = make_alert(RiskLevel.LOW)
    recipient = Recipient(telegram_id=1, min_risk_level="катастрофа")

    # Общесервисный порог — "low", поэтому low-алерт проходит.
    assert dispatcher(FakeQueue())._wants(alert, recipient) is True


def test_portfolio_task_carries_matched_bonds() -> None:
    alert = make_alert()
    bonds = [MatchedBond(isin="RU000A108EF8", name="Эмитент-001Р")]
    recipient = Recipient(telegram_id=42, min_risk_level="low", bonds=bonds)

    task = dispatcher(FakeQueue())._task(alert, recipient, AlertScope.PORTFOLIO, bonds)

    assert task.payload["telegram_id"] == 42
    assert task.payload["scope"] == "portfolio"
    assert task.payload["alerts"][0]["matched_bonds"] == [
        {"isin": "RU000A108EF8", "name": "Эмитент-001Р"}
    ]
    # Поля алерта доезжают до бота как есть.
    assert task.payload["alerts"][0]["signal_type"] == "bankruptcy_filing"


def test_task_payload_does_not_leak_between_recipients() -> None:
    """`matched_bonds` пишется в копию, иначе второй получатель увидит чужие бумаги."""
    alert = make_alert()
    first = Recipient(telegram_id=1, min_risk_level="low")
    second = Recipient(telegram_id=2, min_risk_level="low")
    disp = dispatcher(FakeQueue())

    disp._task(alert, first, AlertScope.PORTFOLIO, [MatchedBond("RU1", "Первая")])
    task = disp._task(alert, second, AlertScope.PORTFOLIO, [MatchedBond("RU2", "Вторая")])

    assert "matched_bonds" not in alert.payload
    assert task.payload["alerts"][0]["matched_bonds"] == [{"isin": "RU2", "name": "Вторая"}]


def test_task_id_is_unique_per_recipient_and_scope() -> None:
    """Общее имя схлопнуло бы всех получателей в одну задачу очереди."""
    names = {
        UserNotificationTask(tg, scope, "msg-1").task_id
        for tg in (1, 2)
        for scope in (AlertScope.PORTFOLIO, AlertScope.MARKET)
    }

    assert len(names) == 4
    assert UserNotificationTask(1, AlertScope.MARKET, "msg-1").task_id.startswith(
        "disclosure-market-1-"
    )


def test_task_id_is_stable_for_the_same_alert() -> None:
    """Дедуп очереди держится на детерминированном имени."""
    first = UserNotificationTask(1, AlertScope.PORTFOLIO, "msg-1").task_id
    second = UserNotificationTask(1, AlertScope.PORTFOLIO, "msg-1").task_id

    assert first == second


async def test_dispatch_submits_every_recipient(monkeypatch: pytest.MonkeyPatch) -> None:
    alert = make_alert()
    queue = FakeQueue()
    disp = dispatcher(queue)
    tasks = [
        disp._task(alert, Recipient(tg, "low"), AlertScope.MARKET, []) for tg in (1, 2, 3)
    ]
    monkeypatch.setattr(disp, "_build_tasks", lambda _: _async(tasks))

    assert await disp.dispatch(alert) == 3
    assert [task.telegram_id for task in queue.submitted] == [1, 2, 3]


async def test_dispatch_survives_a_failing_recipient(monkeypatch: pytest.MonkeyPatch) -> None:
    """Сбой по одному получателю не отменяет рассылку остальным."""
    alert = make_alert()
    queue = FakeQueue(fail_for={2})
    disp = dispatcher(queue)
    tasks = [
        disp._task(alert, Recipient(tg, "low"), AlertScope.MARKET, []) for tg in (1, 2, 3)
    ]
    monkeypatch.setattr(disp, "_build_tasks", lambda _: _async(tasks))

    assert await disp.dispatch(alert) == 2
    assert [task.telegram_id for task in queue.submitted] == [1, 3]


async def _async(value):
    """Готовый результат вместо обращения к БД."""
    return value
