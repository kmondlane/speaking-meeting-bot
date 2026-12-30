"""SQLite database layer for persistent storage.

Provides async database access via aiosqlite for:
- Anonymous user sessions (browser cookie-based)
- Talk persistence (survives server restarts)
- Talk summary persistence
"""

import os
from datetime import datetime, timezone
from typing import Optional

import aiosqlite
from loguru import logger

# Database file path (configurable via environment variable)
DB_PATH = os.getenv("DIADI_DB_PATH", "diadi.db")

# Module-level connection (initialized on startup, closed on shutdown)
_db: Optional[aiosqlite.Connection] = None


async def init_db() -> None:
    """Initialize the database connection and create tables.

    Should be called once during FastAPI startup.
    """
    global _db
    try:
        _db = await aiosqlite.connect(DB_PATH)
        _db.row_factory = aiosqlite.Row
        await _db.execute("PRAGMA journal_mode=WAL")
        await _db.execute("PRAGMA foreign_keys=ON")

        await _db.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                metadata TEXT
            );

            CREATE TABLE IF NOT EXISTS talks (
                id TEXT PRIMARY KEY,
                owner_session_id TEXT NOT NULL REFERENCES user_sessions(id),
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS talk_summaries (
                talk_id TEXT PRIMARY KEY REFERENCES talks(id),
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS preferences (
                owner TEXT PRIMARY KEY,
                facilitator TEXT,
                updated_at TEXT NOT NULL
            );

            -- The weekly note (core/weekly_note.py): who turned it on, and the
            -- last week taken for them.
            CREATE TABLE IF NOT EXISTS weekly_notes (
                account_id TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL,
                time_zone TEXT NOT NULL,
                week TEXT
            );

            -- The stop links sent in those notes, by their hash.
            CREATE TABLE IF NOT EXISTS weekly_note_stops (
                token_hash TEXT PRIMARY KEY,
                account_id TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sign_in_tokens (
                token_hash TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                name TEXT,
                next_path TEXT,
                account_id TEXT,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                requested_by_session TEXT
            );

            CREATE TABLE IF NOT EXISTS talk_files (
                id TEXT PRIMARY KEY,
                -- No foreign key: a talk is saved in the background, and a
                -- file can arrive before that save finishes.
                talk_id TEXT NOT NULL,
                owner_role TEXT NOT NULL,
                visibility TEXT NOT NULL,
                name TEXT NOT NULL,
                content_type TEXT NOT NULL,
                kind TEXT NOT NULL,
                size INTEGER NOT NULL,
                data BLOB NOT NULL,
                created_at TEXT NOT NULL,
                -- Who can open a private file; see private_notes.
                author TEXT
            );

            -- Private preparation. author is 'creator', or for the partner
            -- 'account:<id>' or 'session:<id>': the invite link alone says
            -- nothing about who wrote a note, since the creator has it too.
            CREATE TABLE IF NOT EXISTS private_notes (
                talk_id TEXT NOT NULL,
                author TEXT NOT NULL,
                text TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (talk_id, author)
            );

            -- WhatsApp sync for a pair (docs/diadi-whatsapp.md). One row
            -- per creator and partner; numbers live in data, only for people
            -- who opted in, and are deleted on opt-out or talk deletion.
            CREATE TABLE IF NOT EXISTS whatsapp_pairs (
                id TEXT PRIMARY KEY,
                owner_session_id TEXT,
                owner_account_id TEXT,
                partner_id TEXT NOT NULL,
                group_id TEXT,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- People you added to Diadi yourself, by hand or (later) from
            -- WhatsApp, so a partner can exist before any talk. Talks join
            -- a row through the talk's partner_id (docs/diadi-first-run.md).
            CREATE TABLE IF NOT EXISTS partners (
                id TEXT PRIMARY KEY,
                owner_session_id TEXT,
                owner_account_id TEXT,
                name TEXT NOT NULL,
                relationship_context TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]',
                source TEXT NOT NULL,
                whatsapp_chat_id TEXT,
                photo BLOB,
                photo_type TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_partners_session
                ON partners(owner_session_id);
            CREATE INDEX IF NOT EXISTS idx_partners_account
                ON partners(owner_account_id);

            -- Messages brought in from WhatsApp for a partner, text
            -- encrypted with the server's key (core/chat_store.py). Kept
            -- only as long as the partner is.
            CREATE TABLE IF NOT EXISTS chat_messages (
                partner_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                from_me INTEGER NOT NULL,
                sent_at TEXT NOT NULL,
                body BLOB NOT NULL,
                PRIMARY KEY (partner_id, message_id)
            );

            CREATE INDEX IF NOT EXISTS idx_chat_messages_partner
                ON chat_messages(partner_id, sent_at);

            -- Emoji reactions to kept messages, one row a side
            -- (core/chat_reactions.py). target_id is WhatsApp's own id for
            -- the message; emoji is encrypted, and NULL once taken back.
            CREATE TABLE IF NOT EXISTS chat_reactions (
                partner_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                from_me INTEGER NOT NULL,
                at TEXT NOT NULL,
                emoji BLOB,
                PRIMARY KEY (partner_id, target_id, from_me)
            );

            -- How bringing in one person's chat is going.
            CREATE TABLE IF NOT EXISTS chat_imports (
                partner_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                messages INTEGER NOT NULL DEFAULT 0,
                oldest_at TEXT,
                newest_at TEXT,
                error TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT
            );

            -- What Diadi made of a partner's chat, for the person who
            -- brought it in (core/chat_analysis.py): the result encrypted
            -- with the chat key, under a fingerprint of what it read.
            CREATE TABLE IF NOT EXISTS chat_analyses (
                partner_id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                status TEXT NOT NULL,
                body BLOB,
                analysed_at TEXT,
                attempted_at TEXT
            );

            -- What the person did with a message Diadi suggested for a
            -- partner (core/message_drafts.py): copied, opened in WhatsApp
            -- or dismissed, with the reason given. suggestion_id '*' with
            -- action 'muted' means: suggest nothing for this person. 'hidden'
            -- puts away a thing to keep in mind (core/chat_analysis.py), and 'seen'
            -- an insight that is no longer news (core/coming_up.py). Marks
            -- of the person's own actions only; no message text.
            CREATE TABLE IF NOT EXISTS chat_suggestion_marks (
                partner_id TEXT NOT NULL,
                suggestion_id TEXT NOT NULL,
                action TEXT NOT NULL,
                why TEXT,
                kind TEXT,
                at TEXT NOT NULL,
                PRIMARY KEY (partner_id, suggestion_id)
            );

            -- What Diadi wrote and what the person changed it to, for someone
            -- chosen to try another model with (core/draft_changes.py), as
            -- JSON encrypted with the chat key.
            CREATE TABLE IF NOT EXISTS draft_changes (
                id TEXT PRIMARY KEY,
                partner_id TEXT NOT NULL,
                body BLOB NOT NULL,
                at TEXT NOT NULL
            );

            -- Who you marked for a holiday (core/occasions.py): wished well
            -- some other way, not after all, or left out. occasion_id is the
            -- holiday and its year ("christmas-2026").
            CREATE TABLE IF NOT EXISTS occasion_marks (
                partner_id TEXT NOT NULL,
                occasion_id TEXT NOT NULL,
                action TEXT NOT NULL,
                at TEXT NOT NULL,
                PRIMARY KEY (partner_id, occasion_id)
            );

            -- Your own notes on what to keep in mind about a partner, text
            -- and link encrypted with the chat key (core/partner_notes.py).
            CREATE TABLE IF NOT EXISTS partner_notes (
                id TEXT PRIMARY KEY,
                partner_id TEXT NOT NULL,
                body BLOB NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_partner_notes_partner
                ON partner_notes(partner_id);

            -- When someone whose chat is kept called the owner on WhatsApp
            -- (core/whatsapp_calls.py).
            CREATE TABLE IF NOT EXISTS whatsapp_calls (
                partner_id TEXT NOT NULL,
                call_id TEXT NOT NULL,
                at TEXT NOT NULL,
                video INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (partner_id, call_id)
            );

            -- Goals Diadi proposed for a partner that the person accepted
            -- or dismissed (core/goal_proposals.py). goal is the accepted
            -- words, theirs to edit first; empty for a dismissed one, and
            -- once a talk has been set up with it.
            CREATE TABLE IF NOT EXISTS partner_goals (
                id TEXT PRIMARY KEY,
                owner_session_id TEXT,
                owner_account_id TEXT,
                partner_id TEXT NOT NULL,
                proposal_id TEXT NOT NULL,
                status TEXT NOT NULL,
                goal TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_partner_goals_session
                ON partner_goals(owner_session_id);
            CREATE INDEX IF NOT EXISTS idx_partner_goals_account
                ON partner_goals(owner_account_id);

            -- Words whose messages an account doesn't want kept, as one
            -- encrypted JSON list (core/chat_store.py).
            CREATE TABLE IF NOT EXISTS chat_filters (
                account_id TEXT PRIMARY KEY,
                words BLOB NOT NULL
            );

            -- When Diadi made a WhatsApp group, for the daily cap. No ids.
            CREATE TABLE IF NOT EXISTS whatsapp_groups_made (
                created_at TEXT NOT NULL
            );

            -- Recordings of deleted calls that MeetingBaas hasn't confirmed
            -- deleting (core/recording_deletion.py). Nothing about the call.
            CREATE TABLE IF NOT EXISTS recording_deletions (
                bot_id TEXT PRIMARY KEY,
                session_id TEXT,
                account_id TEXT,
                asked_at TEXT NOT NULL,
                next_try_at TEXT NOT NULL,
                tries INTEGER NOT NULL DEFAULT 0,
                outcome TEXT NOT NULL DEFAULT 'waiting',
                made_by TEXT
            );

            -- Which deployment made each call's bot: only that one may ask for
            -- its recording to be deleted (core/recording_deletion.py).
            CREATE TABLE IF NOT EXISTS bots_made (
                bot_id TEXT PRIMARY KEY,
                made_by TEXT NOT NULL
            );

            -- A call's recording choice at work (core/kept_transcripts.py):
            -- one row per bot sent to a call that has one. The transcript is
            -- encrypted with the chat key.
            CREATE TABLE IF NOT EXISTS call_recordings (
                bot_id TEXT PRIMARY KEY,
                talk_id TEXT,
                made_by TEXT NOT NULL,
                keep TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                next_try_at TEXT,
                transcript BLOB,
                copied_at TEXT,
                asked_at TEXT,
                tries INTEGER NOT NULL DEFAULT 0,
                nothing_tries INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_call_recordings_talk
                ON call_recordings(talk_id);

            CREATE INDEX IF NOT EXISTS idx_whatsapp_pairs_partner
                ON whatsapp_pairs(partner_id);
            CREATE INDEX IF NOT EXISTS idx_whatsapp_pairs_group
                ON whatsapp_pairs(group_id);
            CREATE INDEX IF NOT EXISTS idx_talk_files_talk
                ON talk_files(talk_id);
            CREATE INDEX IF NOT EXISTS idx_talks_owner
                ON talks(owner_session_id);
            CREATE INDEX IF NOT EXISTS idx_talks_created
                ON talks(created_at DESC);
            """
        )
        # Sessions made before accounts existed have no account column yet.
        cursor = await _db.execute("PRAGMA table_info(user_sessions)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "account_id" not in columns:
            await _db.execute("ALTER TABLE user_sessions ADD COLUMN account_id TEXT")
        # Where the summary from the transcript stands (core/call_summary.py).
        cursor = await _db.execute("PRAGMA table_info(call_recordings)")
        columns = {row[1] for row in await cursor.fetchall()}
        for column in (
            "summary TEXT",
            "summary_since TEXT",
            "summary_at TEXT",
            "summary_tries INTEGER NOT NULL DEFAULT 0",
            "safety INTEGER NOT NULL DEFAULT 0",
        ):
            if column.split()[0] not in columns:
                await _db.execute(f"ALTER TABLE call_recordings ADD COLUMN {column}")
        # Links made before they were tied to the browser that asked for them.
        cursor = await _db.execute("PRAGMA table_info(sign_in_tokens)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "requested_by_session" not in columns:
            await _db.execute("ALTER TABLE sign_in_tokens ADD COLUMN requested_by_session TEXT")
        await _give_private_prep_an_author(_db)
        # Recordings waiting since before the deployment was written down.
        cursor = await _db.execute("PRAGMA table_info(recording_deletions)")
        if "made_by" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE recording_deletions ADD COLUMN made_by TEXT")
        # Who filled in a partner's relationship: 'you', or 'diadi' when it
        # is Diadi's guess from the chat, waiting for the person to check it.
        cursor = await _db.execute("PRAGMA table_info(partners)")
        if "relationship_by" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE partners ADD COLUMN relationship_by TEXT")
        # The name someone had before you changed it; NULL until you do.
        # While it is set, the name is yours and no import writes over it.
        cursor = await _db.execute("PRAGMA table_info(partners)")
        if "name_before" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE partners ADD COLUMN name_before TEXT")
        # A note can carry a link (core/partner_notes.py).
        cursor = await _db.execute("PRAGMA table_info(partner_notes)")
        if "url" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE partner_notes ADD COLUMN url BLOB")
        # The kind of file in a message (core/chat_media.py): '' for none,
        # NULL for a message kept before Diadi looked.
        cursor = await _db.execute("PRAGMA table_info(chat_messages)")
        if "media" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE chat_messages ADD COLUMN media TEXT")
        # 1 once the chat was read in full for files and reactions.
        cursor = await _db.execute("PRAGMA table_info(chat_imports)")
        if "detailed" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute(
                "ALTER TABLE chat_imports ADD COLUMN detailed INTEGER NOT NULL DEFAULT 0"
            )
        # When an export was last added. finished_at moves for other things
        # too, such as leaving a word out; for a chat that only ever came from
        # an export it is the best there is to start from.
        cursor = await _db.execute("PRAGMA table_info(chat_imports)")
        if "exported_at" not in {row[1] for row in await cursor.fetchall()}:
            await _db.execute("ALTER TABLE chat_imports ADD COLUMN exported_at TEXT")
            await _db.execute(
                "UPDATE chat_imports SET exported_at = finished_at WHERE partner_id IN "
                "(SELECT id FROM partners WHERE whatsapp_chat_id IS NULL)"
            )
        await _keep_people_from_talks(_db)
        # Numbers typed before Diadi asked for a code, with no chat made: they
        # may be anyone's, and joining asks for a code now.
        await _db.execute(
            "DELETE FROM whatsapp_pairs WHERE group_id IS NULL AND json_valid(data) "
            "AND json_extract(data, '$.proven') IS NULL"
        )
        # Titles are made for you ("Talk with Bob"); the word is "call" now.
        await _db.execute(
            "UPDATE talks SET data = json_set(data, '$.title', "
            "'Call with ' || substr(json_extract(data, '$.title'), 11)) "
            "WHERE json_extract(data, '$.title') LIKE 'Talk with %'"
        )
        await _db.commit()
        logger.info(f"Database initialized at {DB_PATH} (WAL mode, foreign keys ON)")
    except Exception as e:
        logger.error(f"Failed to initialize database at {DB_PATH}: {e}")
        raise


async def _keep_people_from_talks(db: aiosqlite.Connection) -> None:
    """Save people who were named while setting up a talk, before that saved
    them, with the name and words from their latest talk. Only ids made for
    one person ("p_"); see _keep_partner in app/diadi_routes.py. Nobody who
    was removed comes back: removing someone needs their talks gone first."""
    await db.execute(
        "INSERT OR IGNORE INTO partners (id, owner_session_id, owner_account_id, name, "
        "relationship_context, tags, source, created_at, updated_at) "
        "SELECT json_extract(data, '$.partner_id'), owner_session_id, "
        "json_extract(data, '$.owner_account_id'), json_extract(data, '$.partner_name'), "
        "TRIM(COALESCE(json_extract(data, '$.relationship_context'), '')), '[]', 'manual', "
        "created_at, created_at FROM talks "
        "WHERE json_extract(data, '$.partner_id') LIKE 'p\\_%' ESCAPE '\\' "
        "ORDER BY created_at DESC"
    )


async def _give_private_prep_an_author(db: aiosqlite.Connection) -> None:
    """Move private preparation saved when only a role was recorded.

    The partner's goes to the account that keeps the talk, if there is one.
    Otherwise nothing shows who wrote it, so it keeps the author 'invitee',
    which no caller ever has: it stays stored but nobody can open it."""
    partner = (
        "COALESCE((SELECT 'account:' || json_extract(t.data, '$.invitee_account_id') "
        "FROM talks t WHERE t.id = talk_id), 'invitee')"
    )
    cursor = await db.execute("PRAGMA table_info(talk_files)")
    if "author" not in {row[1] for row in await cursor.fetchall()}:
        await db.execute("ALTER TABLE talk_files ADD COLUMN author TEXT")
    await db.execute(
        f"UPDATE talk_files SET author = CASE owner_role WHEN 'creator' THEN 'creator' "
        f"ELSE {partner} END WHERE visibility = 'private' AND author IS NULL"
    )
    cursor = await db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'talk_prep_notes'"
    )
    if await cursor.fetchone():
        await db.execute(
            f"INSERT OR IGNORE INTO private_notes (talk_id, author, text, updated_at) "
            f"SELECT talk_id, CASE role WHEN 'creator' THEN 'creator' ELSE {partner} END, "
            f"text, updated_at FROM talk_prep_notes"
        )
        await db.execute("DROP TABLE talk_prep_notes")


async def close_db() -> None:
    """Close the database connection.

    Should be called during FastAPI shutdown.
    """
    global _db
    if _db:
        await _db.close()
        _db = None
        logger.info(f"Database connection closed ({DB_PATH})")


def get_db() -> aiosqlite.Connection:
    """Get the active database connection.

    Raises:
        RuntimeError: If the database has not been initialized.
    """
    if _db is None:
        logger.error("Database not initialized — init_db() was not called")
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _db


# =========================================================================
# User Session Operations
# =========================================================================


async def create_user_session(session_id: str) -> None:
    """Create a new anonymous user session."""
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO user_sessions (id, created_at, last_seen_at) VALUES (?, ?, ?)",
        (session_id, now, now),
    )
    await db.commit()


async def get_user_session(session_id: str) -> Optional[dict]:
    """Look up a user session by ID. Returns None if not found."""
    db = get_db()
    cursor = await db.execute(
        "SELECT id, created_at, last_seen_at, account_id FROM user_sessions WHERE id = ?",
        (session_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "created_at": row[1],
        "last_seen_at": row[2],
        "account_id": row[3],
    }


async def touch_user_session(session_id: str) -> None:
    """Update the last_seen_at timestamp for a user session."""
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "UPDATE user_sessions SET last_seen_at = ? WHERE id = ?",
        (now, session_id),
    )
    await db.commit()


# =========================================================================
# Accounts (email sign-in links)
# =========================================================================


async def set_session_account(session_id: str, account_id: Optional[str]) -> None:
    """Sign a browser session in to an account (or out, with None)."""
    db = get_db()
    await db.execute(
        "UPDATE user_sessions SET account_id = ? WHERE id = ?", (account_id, session_id)
    )
    await db.commit()


async def save_sign_in_token(
    token_hash: str,
    email: str,
    name: Optional[str],
    next_path: Optional[str],
    expires_at: str,
    account_id: Optional[str] = None,
    requested_by_session: Optional[str] = None,
) -> None:
    """Only the token's hash is kept, so a copy of the database can't sign anyone in.
    With account_id the token confirms that account's new email address.
    requested_by_session is the browser that asked for the link: only that
    browser's own talks move to the account when the link is used."""
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO sign_in_tokens "
        "(token_hash, email, name, next_path, account_id, created_at, expires_at, "
        "requested_by_session) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (token_hash, email, name, next_path, account_id, now, expires_at, requested_by_session),
    )
    await db.commit()


async def recent_sign_in_tokens(email: str, since: str) -> int:
    db = get_db()
    cursor = await db.execute(
        "SELECT COUNT(*) FROM sign_in_tokens WHERE email = ? AND created_at >= ?",
        (email, since),
    )
    row = await cursor.fetchone()
    return int(row[0]) if row else 0


async def use_sign_in_token(token_hash: str, now: str) -> Optional[dict]:
    """Mark a sign-in token used and return it, if it exists, is unused and
    hasn't expired. A token works once."""
    db = get_db()
    cursor = await db.execute(
        "UPDATE sign_in_tokens SET used_at = ? "
        "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
        (now, token_hash, now),
    )
    await db.commit()
    if cursor.rowcount != 1:
        return None
    return await _sign_in_token_row(token_hash)


async def _sign_in_token_row(token_hash: str) -> Optional[dict]:
    db = get_db()
    cursor = await db.execute(
        "SELECT email, name, next_path, account_id, requested_by_session, used_at, expires_at "
        "FROM sign_in_tokens WHERE token_hash = ?",
        (token_hash,),
    )
    row = await cursor.fetchone()
    if not row:
        return None
    return {
        "email": row[0],
        "name": row[1],
        "next": row[2],
        "account_id": row[3],
        "requested_by_session": row[4],
        "used_at": row[5],
        "expires_at": row[6],
    }


async def peek_sign_in_token(token_hash: str, now: str) -> Optional[dict]:
    """A usable sign-in token, without using it (for the confirm screen)."""
    row = await _sign_in_token_row(token_hash)
    if not row or row["used_at"] or row["expires_at"] <= now:
        return None
    return row


async def get_account(account_id: str) -> Optional[dict]:
    db = get_db()
    cursor = await db.execute(
        "SELECT id, email, name, created_at FROM accounts WHERE id = ?", (account_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return {"id": row[0], "email": row[1], "name": row[2], "created_at": row[3]}


async def get_account_by_email(email: str) -> Optional[dict]:
    db = get_db()
    cursor = await db.execute("SELECT id FROM accounts WHERE email = ?", (email,))
    row = await cursor.fetchone()
    return await get_account(row[0]) if row else None


async def create_account(account_id: str, email: str, name: Optional[str]) -> dict:
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO accounts (id, email, name, created_at) VALUES (?, ?, ?, ?)",
        (account_id, email, name, now),
    )
    await db.commit()
    return {"id": account_id, "email": email, "name": name, "created_at": now}


async def rename_account(account_id: str, name: str) -> None:
    db = get_db()
    await db.execute("UPDATE accounts SET name = ? WHERE id = ?", (name, account_id))
    await db.commit()


async def change_account_email(account_id: str, email: str) -> Optional[str]:
    """Move an account to a new email address. Returns the old address. Links
    already sent to the old address stop working."""
    db = get_db()
    account = await get_account(account_id)
    if not account:
        return None
    await db.execute("UPDATE accounts SET email = ? WHERE id = ?", (email, account_id))
    await db.execute(
        "DELETE FROM sign_in_tokens WHERE email = ? AND used_at IS NULL", (account["email"],)
    )
    await db.commit()
    return account["email"]


async def delete_account(account_id: str) -> None:
    """Remove the account, its sign-in tokens, and sign out its sessions."""
    db = get_db()
    account = await get_account(account_id)
    if account:
        await db.execute("DELETE FROM sign_in_tokens WHERE email = ?", (account["email"],))
    await db.execute(
        "UPDATE user_sessions SET account_id = NULL WHERE account_id = ?", (account_id,)
    )
    # Recordings they already asked to delete are still deleted, for nobody.
    await db.execute(
        "UPDATE recording_deletions SET account_id = NULL, session_id = NULL "
        "WHERE account_id = ?",
        (account_id,),
    )
    await db.execute("DELETE FROM chat_filters WHERE account_id = ?", (account_id,))
    await db.execute("DELETE FROM weekly_notes WHERE account_id = ?", (account_id,))
    await db.execute("DELETE FROM weekly_note_stops WHERE account_id = ?", (account_id,))
    await db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    await db.execute("DELETE FROM preferences WHERE owner = ?", (f"account:{account_id}",))
    await db.commit()


async def sessions_for_account(account_id: str) -> list[str]:
    db = get_db()
    cursor = await db.execute(
        "SELECT id FROM user_sessions WHERE account_id = ?", (account_id,)
    )
    return [row[0] for row in await cursor.fetchall()]


async def load_talks_for_account(account_id: str) -> list[str]:
    """Talks this account created or was invited to."""
    db = get_db()
    cursor = await db.execute(
        "SELECT data FROM talks "
        "WHERE json_extract(data, '$.owner_account_id') = ? "
        "OR json_extract(data, '$.invitee_account_id') = ? "
        "ORDER BY created_at DESC",
        (account_id, account_id),
    )
    return [row[0] for row in await cursor.fetchall()]


# =========================================================================
# Talk Persistence Operations
# =========================================================================


async def persist_talk(talk_id: str, owner_session_id: str, data_json: str) -> None:
    """Insert or update a talk in the database."""
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """
        INSERT INTO talks (id, owner_session_id, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at
        """,
        (talk_id, owner_session_id, data_json, now, now),
    )
    await db.commit()


async def load_talk(talk_id: str) -> Optional[str]:
    """Load a talk's JSON data from the database. Returns None if not found."""
    db = get_db()
    cursor = await db.execute("SELECT data FROM talks WHERE id = ?", (talk_id,))
    row = await cursor.fetchone()
    return row[0] if row else None


async def load_talk_by_invite_token(invite_token: str) -> Optional[str]:
    """Load a talk's JSON data by its invite token, so a partner's link keeps
    working after a restart. Returns None if not found."""
    db = get_db()
    cursor = await db.execute(
        "SELECT data FROM talks WHERE json_extract(data, '$.invite_token') = ?",
        (invite_token,),
    )
    row = await cursor.fetchone()
    return row[0] if row else None


async def load_talks_for_owner(owner_session_id: str) -> list[str]:
    """Load all talk JSON blobs for a given owner, newest first."""
    db = get_db()
    cursor = await db.execute(
        "SELECT data FROM talks WHERE owner_session_id = ? ORDER BY created_at DESC",
        (owner_session_id,),
    )
    rows = await cursor.fetchall()
    return [row[0] for row in rows]


async def delete_talk_from_db(talk_id: str) -> bool:
    """Delete a talk from the database. Returns True if deleted."""
    db = get_db()
    # These rows refer to the talk, so they go first.
    await db.execute("DELETE FROM talk_summaries WHERE talk_id = ?", (talk_id,))
    await db.execute("DELETE FROM talk_files WHERE talk_id = ?", (talk_id,))
    await db.execute("DELETE FROM private_notes WHERE talk_id = ?", (talk_id,))
    # The copy of the transcript goes now. The row stays, so that what was to
    # be deleted at MeetingBaas still is (core/kept_transcripts.py).
    await db.execute(
        "UPDATE call_recordings SET talk_id = NULL, transcript = NULL, next_try_at = ? "
        "WHERE talk_id = ?",
        (datetime.now(timezone.utc).isoformat(), talk_id),
    )
    cursor = await db.execute("DELETE FROM talks WHERE id = ?", (talk_id,))
    await db.commit()
    return cursor.rowcount > 0


async def get_talk_owner(talk_id: str) -> Optional[str]:
    """Get the owner_session_id for a talk. Returns None if not found."""
    db = get_db()
    cursor = await db.execute(
        "SELECT owner_session_id FROM talks WHERE id = ?", (talk_id,)
    )
    row = await cursor.fetchone()
    return row[0] if row else None


# =========================================================================
# Talk Summary Persistence Operations
# =========================================================================


# Marks a summary stored encrypted; ones from before are plain JSON.
_SEALED = "enc:"


async def persist_talk_summary(talk_id: str, data_json: str) -> None:
    """Insert or update a talk summary in the database, encrypted with the chat
    key when there is one."""
    from core import chat_store

    if fernet := chat_store._fernet():
        data_json = _SEALED + fernet.encrypt(data_json.encode()).decode()
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """
        INSERT INTO talk_summaries (talk_id, data, created_at)
        VALUES (?, ?, ?)
        ON CONFLICT(talk_id) DO UPDATE SET data = excluded.data, created_at = excluded.created_at
        """,
        (talk_id, data_json, now),
    )
    await db.commit()


async def load_talk_summary(talk_id: str) -> Optional[str]:
    """Load a talk summary's JSON data. Returns None if not found."""
    db = get_db()
    cursor = await db.execute(
        "SELECT data FROM talk_summaries WHERE talk_id = ?", (talk_id,)
    )
    row = await cursor.fetchone()
    if not row or not row[0].startswith(_SEALED):
        return row[0] if row else None
    from core import chat_store

    fernet = chat_store._fernet()
    if fernet is None:
        return None
    return fernet.decrypt(row[0][len(_SEALED) :].encode()).decode()


# =============================================================================
# Talk files and private preparation notes
# =============================================================================

_FILE_COLUMNS = (
    "id, talk_id, owner_role, visibility, name, content_type, kind, size, created_at, author"
)


async def save_talk_file(row: dict, data: bytes) -> None:
    """Store a file added to a talk."""
    db = get_db()
    await db.execute(
        f"INSERT INTO talk_files ({_FILE_COLUMNS}, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            row["id"], row["talk_id"], row["owner_role"], row["visibility"], row["name"],
            row["content_type"], row["kind"], row["size"], row["created_at"],
            row["author"], data,
        ),
    )
    await db.commit()


async def list_talk_files(talk_id: str) -> list[dict]:
    """A talk's files without their content, oldest first."""
    db = get_db()
    cursor = await db.execute(
        f"SELECT {_FILE_COLUMNS} FROM talk_files WHERE talk_id = ? ORDER BY created_at",
        (talk_id,),
    )
    return [dict(row) for row in await cursor.fetchall()]


async def get_talk_file(talk_id: str, file_id: str, with_data: bool = False) -> Optional[dict]:
    """One of a talk's files, with its content if asked."""
    db = get_db()
    columns = _FILE_COLUMNS + (", data" if with_data else "")
    cursor = await db.execute(
        f"SELECT {columns} FROM talk_files WHERE talk_id = ? AND id = ?",
        (talk_id, file_id),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def delete_talk_file(talk_id: str, file_id: str) -> bool:
    db = get_db()
    cursor = await db.execute(
        "DELETE FROM talk_files WHERE talk_id = ? AND id = ?", (talk_id, file_id)
    )
    await db.commit()
    return cursor.rowcount > 0


async def get_private_note(talk_id: str, author: str) -> Optional[dict]:
    db = get_db()
    cursor = await db.execute(
        "SELECT text, updated_at FROM private_notes WHERE talk_id = ? AND author = ?",
        (talk_id, author),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def set_private_note(talk_id: str, author: str, text: str, now: str) -> None:
    db = get_db()
    if text:
        await db.execute(
            "INSERT INTO private_notes (talk_id, author, text, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(talk_id, author) DO UPDATE SET text = excluded.text, "
            "updated_at = excluded.updated_at",
            (talk_id, author, text, now),
        )
    else:
        await db.execute(
            "DELETE FROM private_notes WHERE talk_id = ? AND author = ?", (talk_id, author)
        )
    await db.commit()


async def move_private_prep(old_author: str, new_author: str) -> None:
    """Hand private preparation on when its writer signs in. Where the new
    author already has a note on a talk, both texts are kept in one."""
    db = get_db()
    await db.execute(
        "INSERT INTO private_notes (talk_id, author, text, updated_at) "
        "SELECT talk_id, ?, text, updated_at FROM private_notes WHERE author = ? "
        "ON CONFLICT(talk_id, author) DO UPDATE SET "
        "text = private_notes.text || char(10) || char(10) || excluded.text, "
        "updated_at = MAX(private_notes.updated_at, excluded.updated_at)",
        (new_author, old_author),
    )
    await db.execute("DELETE FROM private_notes WHERE author = ?", (old_author,))
    await db.execute(
        "UPDATE talk_files SET author = ? WHERE author = ?", (new_author, old_author)
    )
    await db.commit()


async def delete_private_prep(author: str) -> None:
    """Delete the private notes and files one person wrote as a partner."""
    db = get_db()
    await db.execute("DELETE FROM private_notes WHERE author = ?", (author,))
    await db.execute(
        "DELETE FROM talk_files WHERE author = ? AND visibility = 'private'", (author,)
    )
    await db.commit()


# =========================================================================
# WhatsApp sync for a pair
# =========================================================================


async def find_whatsapp_pair(
    partner_id: str, owner_session_id: Optional[str], owner_account_id: Optional[str]
) -> Optional[dict]:
    """The pair row for a creator (by account, else session) and partner."""
    db = get_db()
    cursor = await db.execute(
        """
        SELECT id, owner_session_id, owner_account_id, partner_id, group_id, data
        FROM whatsapp_pairs
        WHERE partner_id = ?
          AND ((? IS NOT NULL AND owner_account_id = ?)
               OR (? IS NOT NULL AND owner_session_id = ?))
        ORDER BY created_at
        LIMIT 1
        """,
        (partner_id, owner_account_id, owner_account_id, owner_session_id, owner_session_id),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def find_whatsapp_pair_by_group(group_id: str) -> Optional[dict]:
    db = get_db()
    cursor = await db.execute(
        "SELECT id, owner_session_id, owner_account_id, partner_id, group_id, data "
        "FROM whatsapp_pairs WHERE group_id = ? LIMIT 1",
        (group_id,),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def find_whatsapp_pair_waiting(code: str) -> Optional[dict]:
    """The pair where someone was shown this code. `code` must be letters and
    digits only (the caller's pattern sees to it)."""
    if not code.isalnum():
        return None
    db = get_db()
    cursor = await db.execute(
        "SELECT id, owner_session_id, owner_account_id, partner_id, group_id, data "
        "FROM whatsapp_pairs WHERE instr(data, ?) > 0 LIMIT 1",
        (f'"code":"{code}"',),
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def save_whatsapp_pair(row: dict) -> None:
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """
        INSERT INTO whatsapp_pairs
            (id, owner_session_id, owner_account_id, partner_id, group_id, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            owner_session_id = excluded.owner_session_id,
            owner_account_id = excluded.owner_account_id,
            group_id = excluded.group_id,
            data = excluded.data,
            updated_at = excluded.updated_at
        """,
        (
            row["id"],
            row.get("owner_session_id"),
            row.get("owner_account_id"),
            row["partner_id"],
            row.get("group_id"),
            row["data"],
            now,
            now,
        ),
    )
    await db.commit()


async def delete_whatsapp_pair(pair_id: str) -> None:
    db = get_db()
    await db.execute("DELETE FROM whatsapp_pairs WHERE id = ?", (pair_id,))
    await db.commit()


async def record_whatsapp_group_made(now_iso: str) -> None:
    db = get_db()
    await db.execute("INSERT INTO whatsapp_groups_made (created_at) VALUES (?)", (now_iso,))
    await db.commit()


async def whatsapp_groups_made_since(since_iso: str) -> int:
    db = get_db()
    cursor = await db.execute(
        "SELECT COUNT(*) FROM whatsapp_groups_made WHERE created_at >= ?", (since_iso,)
    )
    row = await cursor.fetchone()
    return int(row[0]) if row else 0


# =========================================================================
# Partners you added yourself
# =========================================================================

_PARTNER_COLUMNS = (
    "id, owner_session_id, owner_account_id, name, relationship_context, tags, "
    "source, whatsapp_chat_id, photo_type, created_at, updated_at, "
    "photo IS NOT NULL AS has_photo, relationship_by, name_before"
)


def _partner_row(row) -> dict:
    import json

    out = dict(row)
    out["tags"] = json.loads(out.get("tags") or "[]")
    out["has_photo"] = bool(out.get("has_photo"))
    return out


async def save_partner(row: dict) -> None:
    """Insert or update a partner (everything but the photo). A name the
    person set themselves (rename_partner) stays, whatever comes in here."""
    import json

    db = get_db()
    await db.execute(
        "INSERT INTO partners (id, owner_session_id, owner_account_id, name, "
        "relationship_context, tags, source, whatsapp_chat_id, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET "
        "name = CASE WHEN partners.name_before IS NULL THEN excluded.name ELSE partners.name END, "
        "relationship_context = excluded.relationship_context, tags = excluded.tags, "
        "whatsapp_chat_id = excluded.whatsapp_chat_id, updated_at = excluded.updated_at",
        (
            row["id"],
            row.get("owner_session_id"),
            row.get("owner_account_id"),
            row["name"],
            row.get("relationship_context", ""),
            json.dumps(row.get("tags", [])),
            row["source"],
            row.get("whatsapp_chat_id"),
            row["created_at"],
            row["updated_at"],
        ),
    )
    await db.commit()


async def describe_partner(
    partner_id: str, relationship_context: str, tags: list[str], now: str
) -> None:
    """The person's own words for the bond. They replace any guess."""
    import json

    db = get_db()
    await db.execute(
        "UPDATE partners SET relationship_context = ?, tags = ?, "
        "relationship_by = 'you', updated_at = ? WHERE id = ?",
        (relationship_context, json.dumps(tags), now, partner_id),
    )
    await db.commit()


async def rename_partner(partner_id: str, name: str, now: str) -> bool:
    """The person's own name for someone. The name from before the first
    change is kept: it is what a WhatsApp export and the other person's side
    of a call go by. True when the name changed."""
    db = get_db()
    cursor = await db.execute(
        "UPDATE partners SET name_before = COALESCE(name_before, name), name = ?, "
        "updated_at = ? WHERE id = ? AND name != ?",
        (name, now, partner_id, name),
    )
    await db.commit()
    return cursor.rowcount > 0


async def suggest_partner_relationship(
    partner_id: str, relationship_context: str, tags: list[str], now: str
) -> bool:
    """Fill in Diadi's guess at the bond, only where the person has written
    nothing themselves: an empty description, or an earlier guess they
    haven't checked. True when it was filled in."""
    import json

    db = get_db()
    cursor = await db.execute(
        "UPDATE partners SET relationship_context = ?, tags = ?, "
        "relationship_by = 'diadi', updated_at = ? WHERE id = ? AND ("
        "relationship_by = 'diadi' OR (relationship_by IS NULL "
        "AND relationship_context = '' AND tags = '[]'))",
        (relationship_context, json.dumps(tags), now, partner_id),
    )
    await db.commit()
    return cursor.rowcount > 0


async def clear_suggested_relationship(partner_id: str, now: str) -> None:
    """Take back a guess made from a chat that is no longer kept."""
    db = get_db()
    await db.execute(
        "UPDATE partners SET relationship_context = '', tags = '[]', "
        "relationship_by = NULL, updated_at = ? WHERE id = ? AND relationship_by = 'diadi'",
        (now, partner_id),
    )
    await db.commit()


async def partners_for(session_id: Optional[str], account_id: Optional[str]) -> list[dict]:
    """Partners this person added: from this browser, or on their account."""
    if not session_id and not account_id:
        return []
    db = get_db()
    cursor = await db.execute(
        f"SELECT {_PARTNER_COLUMNS} FROM partners "
        "WHERE (? IS NOT NULL AND owner_session_id = ?) "
        "OR (? IS NOT NULL AND owner_account_id = ?) ORDER BY created_at",
        (session_id, session_id, account_id, account_id),
    )
    return [_partner_row(r) for r in await cursor.fetchall()]


async def set_partner_photo(partner_id: str, data: bytes, content_type: str, now: str) -> None:
    db = get_db()
    await db.execute(
        "UPDATE partners SET photo = ?, photo_type = ?, updated_at = ? WHERE id = ?",
        (data, content_type, now, partner_id),
    )
    await db.commit()


async def fill_partner_photo(partner_id: str, data: bytes, content_type: str, now: str) -> bool:
    """Save a picture only for someone who has none, so one chosen meanwhile
    stays. Returns whether it was saved."""
    db = get_db()
    cursor = await db.execute(
        "UPDATE partners SET photo = ?, photo_type = ?, updated_at = ? "
        "WHERE id = ? AND photo IS NULL",
        (data, content_type, now, partner_id),
    )
    await db.commit()
    return cursor.rowcount > 0


async def get_partner_photo(partner_id: str) -> Optional[tuple[bytes, str]]:
    db = get_db()
    cursor = await db.execute(
        "SELECT photo, photo_type FROM partners WHERE id = ? AND photo IS NOT NULL",
        (partner_id,),
    )
    row = await cursor.fetchone()
    return (row[0], row[1]) if row else None


# Everything kept for one partner, found by its partner_id alone.
PARTNER_TABLES = (
    "chat_messages",
    "chat_reactions",
    "chat_imports",
    "chat_analyses",
    "chat_suggestion_marks",
    "draft_changes",
    "occasion_marks",
    "partner_notes",
    "whatsapp_calls",
)


async def delete_partner(partner_id: str) -> None:
    """The partner, everything brought in from WhatsApp for them, and your
    notes."""
    db = get_db()
    for table in PARTNER_TABLES:
        await db.execute(f"DELETE FROM {table} WHERE partner_id = ?", (partner_id,))
    await db.execute("DELETE FROM partner_goals WHERE partner_id = ?", (partner_id,))
    await db.execute("DELETE FROM partners WHERE id = ?", (partner_id,))
    await db.commit()


async def adopt_partners(session_id: str, account_id: str) -> None:
    """Partners this browser added before signing in move to the account,
    with the goals it kept or dismissed."""
    db = get_db()
    for table in ("partners", "partner_goals"):
        await db.execute(
            f"UPDATE {table} SET owner_account_id = ? "
            "WHERE owner_session_id = ? AND owner_account_id IS NULL",
            (account_id, session_id),
        )
    await db.commit()


async def delete_partners_of(account_id: str, session_ids: list[str]) -> None:
    """Every partner on the account or added from one of its browsers, and
    every goal kept or dismissed there."""
    db = get_db()
    await db.execute("DELETE FROM partner_goals WHERE owner_account_id = ?", (account_id,))
    for session_id in session_ids:
        await db.execute(
            "DELETE FROM partner_goals WHERE owner_session_id = ? AND owner_account_id IS NULL",
            (session_id,),
        )
    owned = "SELECT id FROM partners WHERE owner_account_id = ?"
    for table in PARTNER_TABLES:
        await db.execute(f"DELETE FROM {table} WHERE partner_id IN ({owned})", (account_id,))
    await db.execute("DELETE FROM partners WHERE owner_account_id = ?", (account_id,))
    for session_id in session_ids:
        orphan = "SELECT id FROM partners WHERE owner_session_id = ? AND owner_account_id IS NULL"
        for table in PARTNER_TABLES:
            await db.execute(f"DELETE FROM {table} WHERE partner_id IN ({orphan})", (session_id,))
        await db.execute(
            "DELETE FROM partners WHERE owner_session_id = ? AND owner_account_id IS NULL",
            (session_id,),
        )
    await db.commit()


async def get_preferences(owner: str) -> Optional[dict]:
    """A person's settings, by 'account:<id>' or 'session:<id>'."""
    cursor = await get_db().execute(
        "SELECT facilitator, updated_at FROM preferences WHERE owner = ?", (owner,)
    )
    row = await cursor.fetchone()
    return {"facilitator": row[0], "updated_at": row[1]} if row else None


async def set_preferences(owner: str, facilitator: Optional[str], now: str) -> None:
    db = get_db()
    await db.execute(
        "INSERT INTO preferences (owner, facilitator, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(owner) DO UPDATE SET facilitator = excluded.facilitator, "
        "updated_at = excluded.updated_at",
        (owner, facilitator, now),
    )
    await db.commit()
