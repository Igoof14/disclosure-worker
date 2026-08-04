# disclosure-parsing-worker

Разбирает раскрытия эмитентов облигаций и рассылает алерты подписчикам бота —
раннее предупреждение о проблемах эмитента.

## Как это работает

1. `POST /parse` принимает раскрытие (`DisclosureEventItem`) и по `event_type`
   выбирает обработчик (`service/handlers/registry.py`).
2. Обработчик прогоняет текст через LLM, сохраняет детали и — для алертных типов —
   агрегированный `risk_signal` + строку в `notification_outbox`
   (`service/handlers/alerting.py`).
3. После коммита `AlertDispatcher` (`service/notifications/fanout.py`) резолвит
   получателей и ставит **по одной задаче Cloud Tasks на пользователя** в бот.

Типы раскрытий:

| Тип | Алерт | Порог риска |
| --- | --- | --- |
| `circumstance` — сообщение ПВО о выявлении обстоятельств | да | по таблице правил |
| `non_fulfillment` — неисполнение обязательств эмитента | да | пол HIGH |
| `payment` — выплаченные доходы по ценным бумагам | **нет** | — |

Раскрытие о выплатах — не событие риска: оно только сохраняется.

## Кому уходит алерт

Две непересекающиеся аудитории (`service/notifications/recipients.py`), как в
`fns-monitoring` и `price-monitoring`:

- **`portfolio`** — у подписчика подключён токен Т-Инвестиций, поэтому в
  `user_bonds` есть его бумаги. Матч по ISIN-ам раскрытия **или** по ИНН эмитента:
  ISIN-ы извлекает LLM, и они покрывают не все выпуски. Наличие токена
  проверяется явно: при его снятии `user_bonds` не чистится, и без проверки
  пользователь попал бы в обе аудитории сразу.
- **`market`** — токена нет, портфеля нет, поэтому идут раскрытия по всем
  эмитентам. Такие задачи ставятся с задержкой `bulk_delay_seconds`, чтобы
  держатели бумаг получили алерт первыми.

Подписку и персональный порог тяжести хранит `disclosure_alert_settings`
(владелец схемы — `bondelo-backend`): `alerts_enabled` и `min_risk_level`
(`low` = все события). Общесервисный `alert_threshold` решает, создавать ли алерт
вообще; персональный порог применяется уже при рассылке.

## Контракт с ботом

`POST {notify_worker_url}` → `/events/disclosure` в `tinek-invest`, OIDC-токен
сервис-аккаунта `notify_service_account` с аудиторией `notify_token_audience`
(бот сверяет её со своим `API_AUDIENCE` — это базовый URL сервиса, а не путь).

```json
{
  "telegram_id": 1825344258,
  "scope": "portfolio",
  "alerts": [{
    "alert_key": "message-id-раскрытия",
    "risk_signal_id": 7,
    "event_id": "id-события-в-ленте",
    "event_url": "https://www.e-disclosure.ru/portal/event.aspx?EventId=...",
    "source_type": "circumstance",
    "signal_type": "bankruptcy_filing",
    "risk_level": "high",
    "issuer_name": "ООО «Эмитент»",
    "issuer_inn": "7701234567",
    "summary": "Подано заявление о признании эмитента банкротом",
    "event_date": "2026-07-20",
    "matched_bonds": [{"isin": "RU000A108EF8", "name": "Эмитент-001Р"}]
  }]
}
```

`source_type` — `circumstance` или `default`. `signal_type` несёт вид
обстоятельства либо вид неисполненного обязательства. У неисполнений
дополнительно приезжают `obligation_type`, `default_kind`, `unfulfilled_amount`
и `currency`.
Список `alerts` всегда из одного элемента (одно раскрытие = один алерт) —
списком он остаётся ради единообразия с остальными `/events/*`.

## Идемпотентность

Три слоя, каждый ловит свой сценарий повтора:

1. `disclosure_risk_signals.source_message_id` UNIQUE — повторный разбор не создаёт сигнал.
2. `notification_outbox.alert_key` UNIQUE — раскрытие разворачивается на
   получателей ровно один раз.
3. Детерминированное имя задачи `disclosure-{scope}-{telegram_id}-{hash}` —
   повторная постановка по тому же получателю схлопывается очередью.

## Разработка

```bash
uv sync
uv run pytest        # юнит-тесты правил и fan-out: без БД, LLM и Cloud Tasks
uv run ruff check .
uv run uvicorn main:app --reload
```

`local_test_circumstance.py` и `local_test_non_fulfillment.py` гоняют тексты из
`texts/` через живой LLM в обход БД и очереди.

### Схема БД

Alembic нет: на старте `create_tables()` зовёт `metadata.create_all`, который
создаёт только **отсутствующие** таблицы и `ALTER` не делает. Любое изменение
существующей таблицы — правка модели **плюс** SQL-скрипт в `migrations/`,
применяемый вручную до деплоя:

```bash
psql "$DATABASE_URL" -f migrations/001_event_fields.sql
```
