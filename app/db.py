import asyncpg
from config import settings

_pool: asyncpg.Pool | None = None

INIT_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT PRIMARY KEY,
    tax_mode VARCHAR(32) NOT NULL DEFAULT 'osno_22',
    inn_daily_count INT NOT NULL DEFAULT 0,
    inn_daily_date DATE NOT NULL DEFAULT CURRENT_DATE,
    inn_total_count INT NOT NULL DEFAULT 0,
    paid_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE users ADD COLUMN IF NOT EXISTS inn_daily_count INT NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS inn_daily_date DATE NOT NULL DEFAULT CURRENT_DATE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS inn_total_count INT NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS paid_until TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS app_settings (
    key VARCHAR(64) PRIMARY KEY,
    value VARCHAR(64) NOT NULL
);

INSERT INTO app_settings (key, value)
VALUES ('free_beta_mode', 'true')
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    raw_text TEXT NOT NULL,
    route_from VARCHAR(128),
    route_to VARCHAR(128),
    cargo_date VARCHAR(64),
    cargo_info TEXT,
    body_type VARCHAR(64),
    weight_t NUMERIC(10, 2),
    deadhead_km NUMERIC(10, 2),
    client_rate NUMERIC(12, 2),
    client_vat BOOLEAN,
    carrier_rate NUMERIC(12, 2),
    carrier_vat BOOLEAN,
    margin NUMERIC(12, 2),
    status VARCHAR(32) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE orders ADD COLUMN IF NOT EXISTS weight_t NUMERIC(10, 2);
ALTER TABLE orders ADD COLUMN IF NOT EXISTS deadhead_km NUMERIC(10, 2);

CREATE INDEX IF NOT EXISTS idx_orders_user_created
    ON orders(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS channel_requests (
    id SERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    type VARCHAR(16) NOT NULL CHECK (type IN ('cargo', 'transport')),
    raw_text TEXT NOT NULL,
    parsed_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    formatted_text TEXT,
    distance_km INT,
    is_distance_approx BOOLEAN NOT NULL DEFAULT FALSE,
    rate_per_km NUMERIC(12, 2),
    status VARCHAR(24) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'ready', 'publishing', 'published', 'failed')),
    channel_chat_id BIGINT,
    channel_mid VARCHAR(128),
    url TEXT,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_channel_requests_user_created
    ON channel_requests(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_channel_requests_status
    ON channel_requests(status, created_at DESC);

CREATE TABLE IF NOT EXISTS channel_posts (
    id SERIAL PRIMARY KEY,
    kind VARCHAR(16) NOT NULL CHECK (kind IN ('admin', 'cargo', 'transport')),
    request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL,
    admin_user_id BIGINT,
    channel_chat_id BIGINT NOT NULL,
    channel_mid VARCHAR(128) NOT NULL,
    url TEXT,
    text TEXT NOT NULL,
    attachments JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (channel_chat_id, channel_mid)
);

ALTER TABLE channel_requests ADD COLUMN IF NOT EXISTS url TEXT;
ALTER TABLE channel_posts ADD COLUMN IF NOT EXISTS url TEXT;

CREATE INDEX IF NOT EXISTS idx_channel_posts_kind_created
    ON channel_posts(kind, created_at DESC);

CREATE TABLE IF NOT EXISTS channel_admins (
    channel_chat_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT TRUE,
    permissions JSONB NOT NULL DEFAULT '[]'::jsonb,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (channel_chat_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_channel_admins_expires
    ON channel_admins(channel_chat_id, expires_at);

CREATE TABLE IF NOT EXISTS channel_admin_sync (
    channel_chat_id BIGINT PRIMARY KEY,
    last_success_at TIMESTAMPTZ,
    last_error_at TIMESTAMPTZ,
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS user_states (
    user_id BIGINT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    state VARCHAR(64) NOT NULL DEFAULT 'idle',
    order_id INT REFERENCES orders(id) ON DELETE SET NULL,
    channel_request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL,
    context JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_mid VARCHAR(128),
    last_text TEXT,
    pending_photo_path TEXT
);

ALTER TABLE user_states ADD COLUMN IF NOT EXISTS last_mid VARCHAR(128);
ALTER TABLE user_states ADD COLUMN IF NOT EXISTS last_text TEXT;
ALTER TABLE user_states ADD COLUMN IF NOT EXISTS pending_photo_path TEXT;
ALTER TABLE user_states ADD COLUMN IF NOT EXISTS channel_request_id INT REFERENCES channel_requests(id) ON DELETE SET NULL;
ALTER TABLE user_states ADD COLUMN IF NOT EXISTS context JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS inn_cache (
    inn VARCHAR(12) PRIMARY KEY,
    payload JSONB NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS shipments (
    id SERIAL PRIMARY KEY,
    token VARCHAR(32) UNIQUE NOT NULL,
    logist_user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    logist_chat_id BIGINT NOT NULL,
    driver_user_id BIGINT,
    status VARCHAR(24) NOT NULL DEFAULT 'waiting',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS shipment_pages (
    id SERIAL PRIMARY KEY,
    shipment_id INT NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    page_num INT NOT NULL,
    file_path TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (shipment_id, page_num)
);

CREATE TABLE IF NOT EXISTS parse_failures (
    id SERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    raw_text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS processed_updates (
    update_key VARCHAR(128) PRIMARY KEY,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS route_cache (
    route_key VARCHAR(256) PRIMARY KEY,
    distance_km INT NOT NULL,
    is_approx BOOLEAN NOT NULL DEFAULT FALSE,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


async def init_db_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(dsn=settings.DATABASE_URL, min_size=1, max_size=10)
        async with _pool.acquire() as conn:
            await conn.execute(INIT_SQL)
    return _pool


async def close_db_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_db_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialized")
    return _pool


async def claim_update(update_key: str) -> bool:
    """Atomically claim a webhook update; False means it was already handled."""
    async with get_db_pool().acquire() as conn:
        inserted = await conn.fetchval(
            """
            INSERT INTO processed_updates (update_key)
            VALUES ($1)
            ON CONFLICT (update_key) DO NOTHING
            RETURNING update_key
            """,
            update_key,
        )
    return inserted is not None
