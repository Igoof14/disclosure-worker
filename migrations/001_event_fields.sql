-- 001: event_id / event_url в detail-таблицах + переименование risk_signals.
--
-- Alembic в воркере нет: create_tables() на старте зовёт metadata.create_all,
-- который создаёт только отсутствующие таблицы и ALTER не делает. Поэтому
-- скрипт применяется ВРУЧНУЮ к базе tinvest ДО деплоя новой ревизии Cloud Run.
--
--   psql "$DATABASE_URL" -f migrations/001_event_fields.sql
--
-- Идемпотентен: повторный прогон безопасен.

BEGIN;

-- Таблица сигналов переименована в disclosure_risk_signals (единый префикс).
-- Индекс idx_risk_signal_inn и констрейнт uq_risk_signal_source_message_id
-- сохраняют старые имена — RENAME их не трогает, модели тоже оставлены как есть.
DO $$
BEGIN
    IF to_regclass('public.risk_signals') IS NOT NULL
       AND to_regclass('public.disclosure_risk_signals') IS NULL
    THEN
        ALTER TABLE risk_signals RENAME TO disclosure_risk_signals;
    END IF;
END $$;

ALTER TABLE disclosure_payments      ADD COLUMN IF NOT EXISTS event_id varchar(255);
ALTER TABLE disclosure_payments      ADD COLUMN IF NOT EXISTS event_url text;
ALTER TABLE disclosure_circumstances ADD COLUMN IF NOT EXISTS event_id varchar(255);
ALTER TABLE disclosure_circumstances ADD COLUMN IF NOT EXISTS event_url text;
ALTER TABLE disclosure_defaults      ADD COLUMN IF NOT EXISTS event_id varchar(255);
ALTER TABLE disclosure_defaults      ADD COLUMN IF NOT EXISTS event_url text;

COMMENT ON COLUMN disclosure_payments.event_id      IS 'id события в ленте раскрытий';
COMMENT ON COLUMN disclosure_payments.event_url     IS 'Ссылка на раскрытие в ленте';
COMMENT ON COLUMN disclosure_circumstances.event_id  IS 'id события в ленте раскрытий';
COMMENT ON COLUMN disclosure_circumstances.event_url IS 'Ссылка на раскрытие в ленте';
COMMENT ON COLUMN disclosure_defaults.event_id      IS 'id события в ленте раскрытий';
COMMENT ON COLUMN disclosure_defaults.event_url     IS 'Ссылка на раскрытие в ленте';

COMMIT;
