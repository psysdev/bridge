import asyncio
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

DB_PATH = Path(__file__).resolve().parent / "bridge.db"
"""
Database file exists in the same location as the current "database.py" python file.
"""

_db = None
"""
Shared database connect. Needs futher elaborating upon.
"""

_db_lock = asyncio.Lock()
"""
Semaphore esque lock. Prevents multiple database operations from interfering with one
another.
"""

def get_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
    """
    Returns the current utc timestamp as an ISO-formatted string.
    """

async def initialize():
    global _db
    """
    Create the database connection and required tables.
    """
    async with _db_lock:
        if _db is not None:
            return
        connection = await aiosqlite.connect(DB_PATH)
        connection.row_factory = aiosqlite.Row
        try:
            await connection.execute("PRAGMA foreign_keys = ON")
            await connection.execute("PRAGMA journal_mode = WAL")

            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS members(
                
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,

                username TEXT NOT NULL,
                display_name TEXT NOT NULL,
                global_name TEXT,

                is_bot  INTEGER NOT NULL DEFAULT 0,

                joined_at TEXT,

                first_recorded_at TEXT NOT NULL,
                last_recorded_at TEXT NOT NULL,

                left_at TEXT,

                PRIMARY KEY (guild_id,user_id)
                )
                """
            )
            await connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_members_user_id ON members(user_id)
                """
            )
            await connection.execute(
                """
                
                CREATE TABLE IF NOT EXISTS projects(
                    project_id INTEGER PRIMARY KEY AUTOINCREMENT,

                    guild_id TEXT NOT NULL,
                    creator_id TEXT NOT NULL,

                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    objectives TEXT,

                    project_type TEXT NOT NULL
                        CHECK(project_type IN ('recruiting', 'showcase')),

                    recruitment_open INTEGER NOT NULL DEFAULT 1
                        CHECK(recruitment_open IN (0, 1)),

                    status TEXT NOT NULL DEFAULT 'DRAFT'
                        CHECK(
                            status IN (
                                'DRAFT',
                                'PUBLISHED',
                                'IN_PROGRESS',
                                'PAUSED',
                                'COMPLETED',
                                'CANCELLED',
                                'ARCHIVED'
                            )
                        ),

                    discord_forum_id TEXT,
                    discord_thread_id TEXT,

                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    published_at TEXT,

                    CHECK (
                        project_type = 'recruiting'
                        OR recruitment_open = 0
                    )
                )

                """
            )
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS project_followers (
                    project_id INTEGER NOT NULL,
                    guild_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    followed_at TEXT NOT NULL,

                    PRIMARY KEY (project_id, guild_id, user_id),

                    FOREIGN KEY (project_id)
                        REFERENCES projects(project_id)
                        ON DELETE CASCADE
                )
                """
            )

            # Store the active reaction-role panel for each server.
            await connection.execute("""
                CREATE TABLE IF NOT EXISTS reaction_role_panels (

                    guild_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

            # Track roles assigned through reactions.
            await connection.execute("""
                CREATE TABLE IF NOT EXISTS reaction_role_grants (

                    guild_id TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    emoji TEXT NOT NULL,

                    role_id TEXT NOT NULL,

                    bot_assigned INTEGER NOT NULL
                        CHECK (bot_assigned IN (0, 1)),

                    granted_at TEXT NOT NULL,

                    PRIMARY KEY (
                        guild_id,
                        message_id,
                        user_id,
                        emoji
                    )
                )
            """)

            await connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_followers_user
                ON project_followers(guild_id, user_id, followed_at)
                """
            )

            await connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_followers_project 
                ON project_followers(project_id, guild_id)
                """
            )
            async with connection.execute(
                "PRAGMA table_info(projects)"
            ) as cursor:
                project_column = {
                    row["name"]
                    for row in await cursor.fetchall()
                }

                if "publication_state" not in project_column:
                    await connection.execute(
                        """
                        ALTER TABLE projects
                        ADD COLUMN publication_state TEXT 
                        NOT NULL DEFAULT 'NOT_PUBLISHED'
                        CHECK (
                        publication_state IN (
                        'NOT_PUBLISHED',
                        'PUBLISHING',
                        'PUBLISHED',
                        'REVIEW_REQUIRED'
                            )
                        )
                        """
                    )

                await connection.execute(
                    """
                    UPDATE projects
                    SET publication_state = 'PUBLISHED'
                    WHERE discord_thread_id IS NOT NULL
                    AND publication_state = 'NOT_PUBLISHED'
                    """
                )

            await connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_projects_creator
                ON projects(guild_id , creator_id)
                """
            )

            await connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_status
                ON projects(guild_id, status)
                """
            )
            await connection.commit()
        except Exception:
            await connection.close()
            raise

        _db = connection

        print(f"Database initialized: {DB_PATH}")

async def upsert_members(members,left_at=None):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    records = []

    for member in members:
        now = get_timestamp()

        joined_at = (
            member.joined_at.isoformat()
            if member.joined_at is not None
            else None
        )

        records.append(
            (
                str(member.guild.id),
                str(member.id),
                str(member.name),
                str(member.display_name),
                getattr(member,"global_name",None),
                int(member.bot),
                joined_at,
                now,
                now,
                left_at
            )
        )

    if not records:
        return 0

    query = """
        INSERT INTO members (
        guild_id,
        user_id,
        username,
        display_name,
        global_name,
        is_bot,
        joined_at,
        first_recorded_at,
        last_recorded_at,
        left_at
        )
        VALUES (?,?,?,?,?,?,?,?,?,?)

        ON CONFLICT (guild_id,user_id)

        DO UPDATE SET

            username = excluded.username,
            display_name = excluded.display_name,
            global_name = excluded.global_name,
            is_bot = excluded.is_bot,

            joined_at = COALESCE(
                excluded.joined_at,
                members.joined_at
            ),

            last_recorded_at = excluded.last_recorded_at,
            left_at = excluded.left_at
            """

    async with _db_lock:
        await _db.executemany(query,records)
        await _db.commit()
    
    return len(records)

async def upsert_member(member, left_at=None):
    return await upsert_members(
        [member],
        left_at=left_at
    )

async def count_members(guild_id):
    if _db is None:
        raise RuntimeError("Database is not initialised!")

    async with _db_lock:
        async with _db.execute(
            """
            SELECT COUNT(*)
            FROM members
            WHERE guild_id = ?
            """,
            (str(guild_id),)
        ) as cursor:

            result = await cursor.fetchone()
        
    return result[0]

async def create_project_draft(
    guild_id,
    creator_id,
    title,
    description,
    project_type,
    objectives=None,
    recruitment_open=None
):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    title = title.strip()
    
    if not title:
        raise ValueError("Project title cannot be empty!")
    
    if title and len(title) > 100:
        raise ValueError("Project title cannot exceed 100 characters!")

    description = description.strip()

    if not description:
        raise ValueError("Project description canot be empty!")
    
    if len(description) > 4000:
        raise ValueError("Project description cannot exceed 4000 characters!")

    if objectives is not None:
        objectives = objectives.strip() or None

        if objectives and len(objectives)>1000:
            raise ValueError("Objectives cannot exceed 1000 characters!")

    if project_type not in ("recruiting","showcase"):
        raise ValueError("Invalid project type!")

    if recruitment_open is None:
        recruitment_open = (project_type == "recruiting")

    if not isinstance(recruitment_open,bool):
        raise TypeError("recruitment_open must be a Boolean!")

    if project_type == "showcase" and recruitment_open:
        raise ValueError("Showcase projects cannot accept contributors!")
    
    now = get_timestamp()

    async with _db_lock:
        async with _db.execute(
            """
            INSERT INTO projects (
                guild_id,
                creator_id,
                title,
                description,
                objectives,
                project_type,
                recruitment_open,
                status,
                created_at,
                updated_at
            )
            VALUES (?,?,?,?,?,?,?,'DRAFT',?,?)
            """,
            (
                str(guild_id),
                str(creator_id),
                title,
                description,
                objectives,
                project_type,
                int(recruitment_open),
                now,
                now
            )
        ) as cursor:
            project_id = cursor.lastrowid

        await _db.commit()

        async with _db.execute(
            """
            SELECT * 
            FROM projects
            WHERE project_id = ?
            """,
            (project_id,)
        ) as cursor:
            row = await cursor.fetchone()
        
        return dict(row)

async def get_project(project_id, guild_id):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:
        async with _db.execute(
            """
            SELECT * 
            FROM projects
            WHERE project_id = ?
            AND guild_id = ?
            """,
            (project_id,str(guild_id))
        ) as cursor:
            project = await cursor.fetchone()
    return dict(project) if project else None


async def update_project_draft(
    project_id,
    guild_id,
    creator_id,
    **changes
):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    allowed_fields = {
        "title",
        "description",
        "objectives",
        "project_type",
        "recruitment_open"
    }

    if not changes:
        raise ValueError("No project changes supplied!")

    if set(changes) - allowed_fields:
        raise ValueError("Attempted to update an unsupported field!")

    async with _db_lock:

        # Retrieve the existing project.
        async with _db.execute(
            """
            SELECT *
            FROM projects
            WHERE project_id = ?
            AND guild_id = ?
            AND creator_id = ?
            """,
            (
                project_id,
                str(guild_id),
                str(creator_id)
            )
        ) as cursor:
            row = await cursor.fetchone()

        if row is None:
            return None

        if row["status"] != "DRAFT":
            raise ValueError("Only project drafts can be edited!")

        current = dict(row)

        # Validate title.
        if "title" in changes:
            if not isinstance(changes["title"], str):
                raise TypeError("Title must be a string!")

            changes["title"] = changes["title"].strip()

            if not changes["title"] or len(changes["title"]) > 100:
                raise ValueError("Invalid project title!")

        # Validate description.
        if "description" in changes:
            if not isinstance(changes["description"], str):
                raise TypeError("Description must be a string!")

            changes["description"] = changes["description"].strip()

            if (
                not changes["description"]
                or len(changes["description"]) > 4000
            ):
                raise ValueError("Invalid project description!")

        # Validate objectives.
        if "objectives" in changes:
            if changes["objectives"] is not None:
                if not isinstance(changes["objectives"], str):
                    raise TypeError("Objectives must be a string!")

                changes["objectives"] = (
                    changes["objectives"].strip() or None
                )
                if changes["objectives"] and len(changes["objectives"]) > 1000:
                    raise ValueError("Objectives cannot exceed 1000 characters!")

        # Determine the resulting project type.
        new_type = changes.get(
            "project_type",
            current["project_type"]
        )

        if new_type not in ("recruiting", "showcase"):
            raise ValueError("Invalid project type!")

        # Determine the resulting recruitment setting.
        new_recruitment = changes.get(
            "recruitment_open",
            bool(current["recruitment_open"])
        )

        if not isinstance(new_recruitment, bool):
            raise TypeError("recruitment_open must be a Boolean!")

        # Enforce project type restrictions.
        if new_type == "showcase":

            if (
                "recruitment_open" in changes
                and new_recruitment
            ):
                raise ValueError(
                    "Showcase projects cannot accept contributors!"
                )

            # Automatically disable recruitment when switching
            # an existing recruiting project to showcase.
            changes["recruitment_open"] = False

        # Build SQL assignments.
        assignments = [
            f"{field} = ?"
            for field in changes
        ]

        # Convert Boolean values into SQLite integers.
        values = [
            int(value) if field == "recruitment_open" else value
            for field, value in changes.items()
        ]

        assignments.append("updated_at = ?")
        values.append(get_timestamp())

        # Add WHERE clause parameters.
        values.extend([
            project_id,
            str(guild_id),
            str(creator_id)
        ])

        query = f"""
            UPDATE projects
            SET {", ".join(assignments)}
            WHERE project_id = ?
            AND guild_id = ?
            AND creator_id = ?
            AND status = 'DRAFT'
        """

        await _db.execute(query, values)
        await _db.commit()

        async with _db.execute(
            """
            SELECT *
            FROM projects
            WHERE project_id = ?
            AND guild_id = ?
            AND creator_id = ?
            """,
            (
                project_id,
                str(guild_id),
                str(creator_id)
            )
        ) as cursor:
            updated = await cursor.fetchone()

        return dict(updated) if updated else None
        
async def close():
    global _db
    async with _db_lock:
        if _db is not None:
            await _db.close()
            _db = None

            print("Database connection closed.")

async def list_creator_projects(guild_id,creator_id,limit=20):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    limit = max(1,min(int(limit),100))

    async with _db_lock:
        async with _db.execute(
            """
            SELECT * 
            FROM projects
            WHERE guild_id = ?
            AND creator_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (str(guild_id),str(creator_id),limit)
        ) as cursor:
            projects = await cursor.fetchall()

    return [dict(project) for project in projects]


async def begin_project_publish(project_id, guild_id, creator_id):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:
        cursor = await _db.execute(
            """
            UPDATE projects
            SET publication_state = 'PUBLISHING',
                updated_at = ?
            WHERE project_id = ?
            AND guild_id = ?
            AND creator_id = ?
            AND status = 'DRAFT'
            AND publication_state = 'NOT_PUBLISHED'
            AND discord_thread_id IS NULL
            """,
            (
                get_timestamp(),
                project_id,
                str(guild_id),
                str(creator_id)
            )
        )

        await _db.commit()
        reserved = cursor.rowcount == 1
        await cursor.close()

    return reserved


async def finish_project_publish(
    project_id,
    guild_id,
    creator_id,
    forum_id,
    thread_id
):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    now = get_timestamp()

    async with _db_lock:
        cursor = await _db.execute(
            """
            UPDATE projects
            SET status = 'PUBLISHED',
                publication_state = 'PUBLISHED',
                discord_forum_id = ?,
                discord_thread_id = ?,
                published_at = ?,
                updated_at = ?
            WHERE project_id = ?
            AND guild_id = ?
            AND creator_id = ?
            AND status = 'DRAFT'
            AND publication_state = 'PUBLISHING'
            AND discord_thread_id IS NULL
            """,
            (
                str(forum_id),
                str(thread_id),
                now,
                now,
                project_id,
                str(guild_id),
                str(creator_id)
            )
        )

        await _db.commit()
        saved = cursor.rowcount == 1
        await cursor.close()

    return saved


async def release_project_publish(project_id):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:
        await _db.execute(
            """
            UPDATE projects
            SET publication_state = 'NOT_PUBLISHED',
                updated_at = ?
            WHERE project_id = ?
            AND publication_state = 'PUBLISHING'
            AND discord_thread_id IS NULL
            """,
            (get_timestamp(), project_id)
        )

        await _db.commit()


async def mark_project_publish_review(project_id):
    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:
        await _db.execute(
            """
            UPDATE projects
            SET publication_state = 'REVIEW_REQUIRED',
                updated_at = ?
            WHERE project_id = ?
            AND publication_state = 'PUBLISHING'
            AND discord_thread_id IS NULL
            """,
            (get_timestamp(), project_id)
        )

        await _db.commit()
async def follow_project(project_id, guild_id, user_id):
    if _db is None:
        raise RuntimeError(
            "Database has not been initialised!"
        )

    async with _db_lock:
        async with _db.execute(
            """
            SELECT * 
            FROM projects
            WHERE project_id = ?
            AND guild_id = ?
            """,
            (project_id, str(guild_id))
        ) as cursor:
            row = await cursor.fetchone()

        if row is None:
            return {
                "result" : "NOT_FOUND",
                "project" : None
            }
        project = dict(row)
        allowed_statuses = {
            "PUBLISHED",
            "IN_PROGRESS",
            "PAUSED"
        }
        if project["status"] not in allowed_statuses:
            return {
                "result" : "NOT_FOLLOWABLE",
                "project" : project
            }
        async with _db.execute(
            """
            INSERT OR IGNORE INTO project_followers (
                project_id,
                guild_id,
                user_id,
                followed_at
            )
            VALUES (?,?,?,?)
            """,
            (
                project_id,
                str(guild_id),
                str(user_id),
                get_timestamp()
            ) 
        ) as cursor:
            inserted = cursor.rowcount == 1
        await _db.commit()

    return {
        "result" : "FOLLOWED" if inserted else "ALREADY_FOLLOWING",
        "project" : project
    }


async def unfollow_project(project_id, guild_id, user_id):
    """Remove a member's project follow record."""

    if _db is None:
        raise RuntimeError(
            "Database has not been initialized!"
        )

    async with _db_lock:

        # Verify that the project exists.
        async with _db.execute(
            """
            SELECT *
            FROM projects
            WHERE project_id = ?
            AND guild_id = ?
            """,
            (project_id, str(guild_id))
        ) as cursor:

            row = await cursor.fetchone()

        if row is None:
            return {
                "result": "NOT_FOUND",
                "project": None
            }

        project = dict(row)

        # Remove the follower relationship.
        async with _db.execute(
            """
            DELETE FROM project_followers
            WHERE project_id = ?
            AND guild_id = ?
            AND user_id = ?
            """,
            (
                project_id,
                str(guild_id),
                str(user_id)
            )
        ) as cursor:

            deleted = cursor.rowcount == 1

        await _db.commit()

    return {
        "result": "UNFOLLOWED" if deleted else "NOT_FOLLOWING",
        "project": project
    }

async def list_followed_projects(guild_id, user_id, limit=20):

    if _db is None:
        raise RuntimeError(
            "Database has not been initialized!"
        )

    limit = max(1, min(int(limit), 100))

    async with _db_lock:

        async with _db.execute(
            """
            SELECT
                projects.*,
                project_followers.followed_at

            FROM project_followers

            INNER JOIN projects
                ON projects.project_id =
                   project_followers.project_id

                AND projects.guild_id =
                    project_followers.guild_id

            WHERE project_followers.guild_id = ?
            AND project_followers.user_id = ?

            ORDER BY project_followers.followed_at DESC

            LIMIT ?
            """,
            (
                str(guild_id),
                str(user_id),
                limit
            )
        ) as cursor:

            rows = await cursor.fetchall()

    return [dict(row) for row in rows]
    

async def count_project_followers(project_id, guild_id):
    """Return the number of followers for a project."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            SELECT COUNT(*)
            FROM project_followers
            WHERE project_id = ?
            AND guild_id = ?
            """,
            (project_id, str(guild_id))
        ) as cursor:

            result = await cursor.fetchone()

    return result[0]

async def save_reaction_role_panel(guild_id, channel_id, message_id):
    """Save or replace the active reaction-role panel."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        await _db.execute(
            """
            INSERT INTO reaction_role_panels (
                guild_id,
                channel_id,
                message_id,
                created_at
            )
            VALUES (?, ?, ?, ?)

            ON CONFLICT(guild_id)
            DO UPDATE SET
                channel_id = excluded.channel_id,
                message_id = excluded.message_id,
                created_at = excluded.created_at
            """,
            (
                str(guild_id),
                str(channel_id),
                str(message_id),
                get_timestamp()
            )
        )

        await _db.commit()


async def get_reaction_role_panel(guild_id):
    """Retrieve the active panel for a server."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            SELECT *
            FROM reaction_role_panels
            WHERE guild_id = ?
            """,
            (str(guild_id),)
        ) as cursor:

            row = await cursor.fetchone()

    return dict(row) if row else None


async def get_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji
):
    """Retrieve a specific reaction-role assignment."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            SELECT *
            FROM reaction_role_grants
            WHERE guild_id = ?
            AND message_id = ?
            AND user_id = ?
            AND emoji = ?
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji
            )
        ) as cursor:

            row = await cursor.fetchone()

    return dict(row) if row else None


async def save_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji,
    role_id,
    bot_assigned
):
    """Record a reaction-role assignment."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            INSERT OR IGNORE INTO reaction_role_grants (
                guild_id,
                message_id,
                user_id,
                emoji,
                role_id,
                bot_assigned,
                granted_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji,
                str(role_id),
                int(bot_assigned),
                get_timestamp()
            )
        ) as cursor:

            inserted = cursor.rowcount == 1

        await _db.commit()

    return inserted


async def delete_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji
):
    """Delete a reaction-role assignment record."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        await _db.execute(
            """
            DELETE FROM reaction_role_grants
            WHERE guild_id = ?
            AND message_id = ?
            AND user_id = ?
            AND emoji = ?
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji
            )
        )

        await _db.commit()

async def save_reaction_role_panel(guild_id, channel_id, message_id):
    """Save or replace the active reaction-role panel."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        await _db.execute(
            """
            INSERT INTO reaction_role_panels (
                guild_id,
                channel_id,
                message_id,
                created_at
            )
            VALUES (?, ?, ?, ?)

            ON CONFLICT(guild_id)
            DO UPDATE SET
                channel_id = excluded.channel_id,
                message_id = excluded.message_id,
                created_at = excluded.created_at
            """,
            (
                str(guild_id),
                str(channel_id),
                str(message_id),
                get_timestamp()
            )
        )

        await _db.commit()


async def get_reaction_role_panel(guild_id):
    """Retrieve the active panel for a server."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            SELECT *
            FROM reaction_role_panels
            WHERE guild_id = ?
            """,
            (str(guild_id),)
        ) as cursor:

            row = await cursor.fetchone()

    return dict(row) if row else None


async def get_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji
):
    """Retrieve a specific reaction-role assignment."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            SELECT *
            FROM reaction_role_grants
            WHERE guild_id = ?
            AND message_id = ?
            AND user_id = ?
            AND emoji = ?
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji
            )
        ) as cursor:

            row = await cursor.fetchone()

    return dict(row) if row else None


async def save_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji,
    role_id,
    bot_assigned
):
    """Record a reaction-role assignment."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        async with _db.execute(
            """
            INSERT OR IGNORE INTO reaction_role_grants (
                guild_id,
                message_id,
                user_id,
                emoji,
                role_id,
                bot_assigned,
                granted_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji,
                str(role_id),
                int(bot_assigned),
                get_timestamp()
            )
        ) as cursor:

            inserted = cursor.rowcount == 1

        await _db.commit()

    return inserted


async def delete_reaction_role_grant(
    guild_id,
    message_id,
    user_id,
    emoji
):
    """Delete a reaction-role assignment record."""

    if _db is None:
        raise RuntimeError("Database has not been initialized!")

    async with _db_lock:

        await _db.execute(
            """
            DELETE FROM reaction_role_grants
            WHERE guild_id = ?
            AND message_id = ?
            AND user_id = ?
            AND emoji = ?
            """,
            (
                str(guild_id),
                str(message_id),
                str(user_id),
                emoji
            )
        )

        await _db.commit()
