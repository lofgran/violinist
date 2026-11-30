-- =====================================================================
-- 002_tags_archive.sql — Phase 1 Library: tags, archive, duplicate check.
--
-- Upgrades an existing version-1 database. schema.sql has the same
-- changes for brand-new databases (see migrations/README.md).
--
-- What it adds:
--   tags          labels for grouping/filtering songs (Lessons, Scales ...)
--   song_tags     which songs carry which tags (a song can have many)
--   songs.archived_at   archive instead of delete (NULL = active)
--   songs.content_hash  fingerprint of the score, to warn about duplicates
--   default tags  the starting set; rename/add/delete them in Settings
-- =====================================================================

-- tags: one row per label. Shared by all profiles (the library is shared).
CREATE TABLE tags (
    id           INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL UNIQUE COLLATE NOCASE, -- e.g. 'Lessons'; 'lessons' counts as the same
    description  TEXT,                                   -- tooltip, e.g. 'Lesson pieces and études'
    sort_order   INTEGER NOT NULL DEFAULT 0,             -- position in chips/sections, low first
    created_at   TEXT    NOT NULL
);

-- song_tags: many-to-many link. Deleting a song or a tag removes its links.
CREATE TABLE song_tags (
    song_id  INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (song_id, tag_id)
);
CREATE INDEX idx_song_tags_tag ON song_tags(tag_id);

-- Archive: hidden from the Library unless "Show archived" is on.
-- Notes, recordings and marks are kept. NULL = active.
ALTER TABLE songs ADD COLUMN archived_at TEXT;

-- SHA-256 (hex) of the imported score file's bytes. Same hash = same file,
-- so the importer can warn "already in your library". NULL = no score yet.
ALTER TABLE songs ADD COLUMN content_hash TEXT;

-- Default tags (sort_order spaced by 10 so new ones can slot between).
INSERT INTO tags (name, description, sort_order, created_at) VALUES
    ('Lessons',             'Lesson pieces and studies (études)',          10, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Performance',         'Recital, concert and audition pieces',        20, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Scales & arpeggios',  'Scales, arpeggios, thirds, octaves',          30, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Technique',           'Shifting, bowing, double stops, vibrato drills', 40, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Orchestra & ensemble','Parts for orchestra, quartet and other groups', 50, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Sight-reading',       'Music for reading practice',                  60, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Theory & ear',        'Theory, intervals, ear training',             70, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));
