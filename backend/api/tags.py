"""
api/tags.py — tags for grouping and filtering the Library.

Routes:
    GET    /api/tags            all tags, in display order, with how many songs use each
    POST   /api/tags            add a tag {name, description?}
    PATCH  /api/tags/{id}       rename / change description
    DELETE /api/tags/{id}       remove a tag (songs keep everything else)
    PUT    /api/tags/order      set the display order {ids: [3, 1, 2, ...]}

How it fits the app:
    Tags are chips on the Library, sections when "Group by tag" is on, and
    a picker on the Song page and import dialog. Settings → Tags manages
    them. The defaults (Lessons, Performance, Scales & arpeggios, ...)
    come from migrations/002_tags_archive.sql. A song can have many tags.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator

from backend.db import db

router = APIRouter(prefix="/api", tags=["tags"])

# Longest tag name, in characters. Short keeps chips readable.
MAX_TAG_CHARS = 40

# Gap between sort_order values (10, 20, 30 ...), leaving room to slot new ones in.
SORT_STEP = 10


class TagIn(BaseModel):
    """Body for creating or changing a tag. PATCH may send only some fields."""

    name: str | None = Field(default=None, max_length=MAX_TAG_CHARS)
    description: str | None = Field(default=None, max_length=200)

    @field_validator("name", "description")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        """Trim spaces and collapse inner runs of spaces; empty -> None."""
        if value is None:
            return None
        value = " ".join(value.split())
        return value or None


class TagOrder(BaseModel):
    """Body for reordering: every tag id, in the wanted order."""

    ids: list[int]


@router.get("/tags")
def list_tags() -> list[dict]:
    """Return all tags in display order.

    Each item: {id, name, description, sort_order, created_at,
    song_count (active songs), archived_count (archived songs)}.
    """
    with db.open_db() as conn:
        return _tag_rows(conn)


@router.post("/tags", status_code=201)
def create_tag(tag: TagIn) -> dict:
    """Add a tag at the end of the list. Names are unique, ignoring case (409 if taken)."""
    if not tag.name:
        raise HTTPException(422, "A tag needs a name.")
    with db.open_db() as conn:
        last = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM tags").fetchone()[0]
        try:
            cursor = conn.execute(
                "INSERT INTO tags (name, description, sort_order, created_at) VALUES (?, ?, ?, ?)",
                (tag.name, tag.description, last + SORT_STEP, db.now_utc()),
            )
        except sqlite3.IntegrityError as err:
            raise HTTPException(409, f"There is already a tag called “{tag.name}”.") from err
        return _tag_rows(conn, cursor.lastrowid)[0]


@router.patch("/tags/{tag_id}")
def update_tag(tag_id: int, tag: TagIn) -> dict:
    """Rename a tag or change its description. Songs keep the tag."""
    sent = tag.model_dump(exclude_unset=True)
    if "name" in sent and not tag.name:
        raise HTTPException(422, "A tag needs a name.")
    with db.open_db() as conn:
        _require_tag(conn, tag_id)
        try:
            for column in ("name", "description"):
                if column in sent:
                    conn.execute(
                        f"UPDATE tags SET {column} = ? WHERE id = ?",
                        (getattr(tag, column), tag_id),
                    )
        except sqlite3.IntegrityError as err:
            raise HTTPException(409, f"There is already a tag called “{tag.name}”.") from err
        return _tag_rows(conn, tag_id)[0]


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: int) -> Response:
    """Remove a tag. Songs that had it simply lose that label (nothing else changes)."""
    with db.open_db() as conn:
        _require_tag(conn, tag_id)
        conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))  # song_tags cascade
    return Response(status_code=204)


@router.put("/tags/order")
def reorder_tags(order: TagOrder) -> list[dict]:
    """Set the display order. ``ids`` must list every tag exactly once.

    Returns:
        All tags in the new order.
    """
    with db.open_db() as conn:
        existing = {row[0] for row in conn.execute("SELECT id FROM tags")}
        if sorted(order.ids) != sorted(existing):
            raise HTTPException(422, "Send every tag id exactly once.")
        conn.executemany(
            "UPDATE tags SET sort_order = ? WHERE id = ?",
            [((i + 1) * SORT_STEP, tag_id) for i, tag_id in enumerate(order.ids)],
        )
        return _tag_rows(conn)


def _tag_rows(conn: sqlite3.Connection, tag_id: int | None = None) -> list[dict]:
    """Load tags with song counts, in display order (sort_order, then name)."""
    where = "WHERE t.id = ?" if tag_id is not None else ""
    params = (tag_id,) if tag_id is not None else ()
    rows = conn.execute(
        f"""
        SELECT t.*,
               -- s.id IS NOT NULL: a tag with no songs still gets one joined
               -- row (all NULLs) and must count 0, not 1.
               COUNT(CASE WHEN s.id IS NOT NULL AND s.archived_at IS NULL THEN 1 END)
                                                                     AS song_count,
               COUNT(CASE WHEN s.archived_at IS NOT NULL THEN 1 END) AS archived_count
          FROM tags t
          LEFT JOIN song_tags st ON st.tag_id = t.id
          LEFT JOIN songs s ON s.id = st.song_id
          {where}
         GROUP BY t.id
         ORDER BY t.sort_order, t.name COLLATE NOCASE
        """,
        params,
    )
    return [dict(row) for row in rows]


def _require_tag(conn: sqlite3.Connection, tag_id: int) -> None:
    """Raise 404 if the tag does not exist."""
    if conn.execute("SELECT 1 FROM tags WHERE id = ?", (tag_id,)).fetchone() is None:
        raise HTTPException(404, "Tag not found.")
