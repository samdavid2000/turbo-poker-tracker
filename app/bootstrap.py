from sqlalchemy import text

from app.db import engine


def bootstrap_database() -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1
                        FROM pg_enum e
                        JOIN pg_type t ON e.enumtypid = t.oid
                        WHERE t.typname = 'game_type_enum'
                          AND e.enumlabel = 'CASH'
                    ) THEN
                        ALTER TYPE game_type_enum RENAME VALUE 'CASH' TO 'cash';
                    END IF;

                    IF EXISTS (
                        SELECT 1
                        FROM pg_enum e
                        JOIN pg_type t ON e.enumtypid = t.oid
                        WHERE t.typname = 'game_type_enum'
                          AND e.enumlabel = 'TOURNAMENT'
                    ) THEN
                        ALTER TYPE game_type_enum
                        RENAME VALUE 'TOURNAMENT' TO 'tournament';
                    END IF;

                    IF EXISTS (
                        SELECT 1
                        FROM pg_enum e
                        JOIN pg_type t ON e.enumtypid = t.oid
                        WHERE t.typname = 'game_type_enum'
                          AND e.enumlabel = 'HOME'
                    ) THEN
                        ALTER TYPE game_type_enum RENAME VALUE 'HOME' TO 'home';
                    END IF;
                END
                $$;
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TYPE game_type_enum
                ADD VALUE IF NOT EXISTS 'casino'
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS dashboard_user_id INTEGER NULL
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS users_dashboard_user_id_key
                ON users (dashboard_user_id)
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS name VARCHAR(120) NULL
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT FALSE
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS share_stats BOOLEAN NOT NULL DEFAULT TRUE
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE sessions
                ADD COLUMN IF NOT EXISTS game_name VARCHAR(120) NULL
                """
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ NULL
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE users
                SET name = CASE email
                    WHEN 'avi@email.com' THEN 'Avi Urbach'
                    WHEN 'samdavid2000@hotmail.com' THEN 'Samuel Hernandez'
                    WHEN 'joseral1@outlook.es' THEN 'Joshua Alberty'
                    ELSE name
                END
                WHERE email IN (
                    'avi@email.com',
                    'samdavid2000@hotmail.com',
                    'joseral1@outlook.es'
                )
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE users
                SET name = split_part(email, '@', 1)
                WHERE name IS NULL
                """
            )
        )
        connection.execute(
            text(
                """
                WITH first_user AS (
                    SELECT id
                    FROM users
                    ORDER BY created_at ASC, id ASC
                    LIMIT 1
                )
                UPDATE users
                SET is_admin = TRUE
                WHERE id IN (SELECT id FROM first_user)
                  AND NOT EXISTS (
                      SELECT 1
                      FROM users
                      WHERE is_admin = TRUE
                  )
                """
            )
        )
