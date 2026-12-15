CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mobile_number VARCHAR(20) UNIQUE NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS theatres (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(200) NOT NULL,
    city VARCHAR(100) NOT NULL,
    source_url TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS movies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(250) NOT NULL,
    language VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS shows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    theatre_id UUID NOT NULL REFERENCES theatres(id),
    movie_id UUID NOT NULL REFERENCES movies(id),
    show_date DATE NOT NULL,
    show_time TIME NOT NULL,
    ticket_tier VARCHAR(100) NOT NULL DEFAULT 'STANDARD',
    format VARCHAR(100) NOT NULL DEFAULT 'UNKNOWN',

    ever_opened BOOLEAN NOT NULL DEFAULT FALSE,
    current_status VARCHAR(30) NOT NULL DEFAULT 'NOT_OPENED',

    first_opened_at TIMESTAMPTZ,
    last_checked_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT valid_show_status CHECK (
        current_status IN (
            'NOT_OPENED',
            'AVAILABLE',
            'FAST_FILLING',
            'ALMOST_FULL',
            'SOLD_OUT',
            'UNKNOWN'
        )
    ),

    CONSTRAINT unique_show_slot UNIQUE (
        theatre_id,
        movie_id,
        show_date,
        show_time,
        ticket_tier,
        format
    )
);

CREATE TABLE IF NOT EXISTS user_subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    show_id UUID NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    subscribed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE(user_id, show_id)
);

CREATE TABLE IF NOT EXISTS status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    show_id UUID NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    old_status VARCHAR(30),
    new_status VARCHAR(30) NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_devices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    fcm_token TEXT NOT NULL UNIQUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    show_id UUID NOT NULL REFERENCES shows(id) ON DELETE CASCADE,
    status_history_id UUID NOT NULL REFERENCES status_history(id),
    title VARCHAR(250) NOT NULL,
    message TEXT NOT NULL,
    sent_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE(user_id, status_history_id)
);

CREATE INDEX IF NOT EXISTS idx_shows_date
ON shows(show_date);

CREATE INDEX IF NOT EXISTS idx_shows_status
ON shows(current_status);

CREATE INDEX IF NOT EXISTS idx_subscriptions_user
ON user_subscriptions(user_id, is_active);

CREATE INDEX IF NOT EXISTS idx_subscriptions_show
ON user_subscriptions(show_id, is_active);

CREATE INDEX IF NOT EXISTS idx_status_history_show
ON status_history(show_id, changed_at DESC);

CREATE INDEX IF NOT EXISTS idx_notifications_user
ON notifications(user_id, created_at DESC);
