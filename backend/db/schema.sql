-- =====================================================================
-- schema.sql — Violinist database, schema version 3 (newest).
--
-- History: v1 Phase 0 tables. v2 (migrations/002_tags_archive.sql):
--          tags, song_tags, songs.archived_at, songs.content_hash.
--          v3 (migrations/003_scan_import.sql): songs.my_part_id.
--
-- What it is: the full, NEWEST list of tables. db.py runs this once
-- when violinist.db is first created, then stamps PRAGMA user_version
-- with the newest version.
--
-- Later changes: add backend/db/migrations/00N_<what>.sql (upgrades
-- existing databases) AND make the same change here (new databases).
-- See migrations/README.md.
--
-- Conventions used everywhere:
--   id          INTEGER PRIMARY KEY  (SQLite auto-assigns 1, 2, 3 ...)
--   *_at        TEXT, ISO-8601 in UTC, e.g. '2026-11-29T18:04:12+00:00'
--   date        TEXT, local calendar day 'YYYY-MM-DD' (practice day, lesson day)
--   booleans    INTEGER 0 = no, 1 = yes
--   JSON        TEXT holding JSON (read/write with json.loads / json.dumps)
--   paths       TEXT, RELATIVE to the data folder (~/Violinist), so the
--               folder can move without breaking rows
--   profile_id  NULL in annotations/recordings = belongs to the teacher
-- =====================================================================

-- ---------------------------------------------------------------------
-- profiles: people who use the app (you, family). One default at start.
-- ---------------------------------------------------------------------
CREATE TABLE profiles (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,              -- shown in the profile chip, e.g. 'You'
    initials    TEXT    NOT NULL,              -- 1-2 letters in the round avatar, e.g. 'Y'
    is_default  INTEGER NOT NULL DEFAULT 0,    -- 1 = profile used when none is chosen
    created_at  TEXT    NOT NULL
);

-- ---------------------------------------------------------------------
-- settings: one row per (profile, setting). Value is JSON so numbers,
-- text, true/false and small lists all fit. Known keys + defaults and
-- units are listed in db.py DEFAULT_SETTINGS.
-- ---------------------------------------------------------------------
CREATE TABLE settings (
    profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    key         TEXT    NOT NULL,              -- e.g. 'intonation_tolerance_cents'
    value       TEXT    NOT NULL,              -- JSON, e.g. '10'
    updated_at  TEXT    NOT NULL,
    PRIMARY KEY (profile_id, key)
);

-- ---------------------------------------------------------------------
-- songs: pieces and drills in the Library.
-- Files for a song live in songs/<id>/ (score.musicxml = current score).
-- ---------------------------------------------------------------------
CREATE TABLE songs (
    id                INTEGER PRIMARY KEY,
    title             TEXT    NOT NULL,
    kind              TEXT    NOT NULL DEFAULT 'piece'
                              CHECK (kind IN ('piece', 'drill')),
    composer          TEXT,                    -- optional, free text
    source_kind       TEXT    NOT NULL DEFAULT 'musicxml'
                              CHECK (source_kind IN ('musicxml', 'pdf', 'scan', 'app')),
                                               -- how it got in: MusicXML file, PDF or photo
                                               -- read by homr ('scan' = photos), or made in
                                               -- the app (song entry, blank score, drills)
    source_note       TEXT,                    -- where it is from, e.g. 'Book 2 · p.12'
    key_signature     TEXT,                    -- e.g. 'D major'
    time_signature    TEXT,                    -- e.g. '4/4'
    target_tempo_bpm  REAL,                    -- goal tempo, beats per minute
    needs_check       INTEGER NOT NULL DEFAULT 0,  -- 1 = scan import has measures still to check
                                                   --     (details: songs/<id>/scan/check.json)
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL,
    archived_at       TEXT,                    -- v2: set = archived (hidden from Library); NULL = active
    content_hash      TEXT,                    -- v2: SHA-256 hex of the imported score file, for
                                               -- duplicate warnings; NULL = no score yet
    my_part_id        TEXT                     -- v3: MusicXML part id you play, e.g. 'P1';
                                               -- NULL = first part (see 003_scan_import.sql)
);

-- ---------------------------------------------------------------------
-- tags (v2): labels for grouping/filtering songs. Shared by all profiles.
-- A song can have many tags (song_tags). Defaults are inserted at the
-- end of this file; rename/add/delete them in Settings.
-- ---------------------------------------------------------------------
CREATE TABLE tags (
    id           INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL UNIQUE COLLATE NOCASE, -- e.g. 'Lessons'; 'lessons' counts as the same
    description  TEXT,                                   -- tooltip, e.g. 'Lesson pieces and études'
    sort_order   INTEGER NOT NULL DEFAULT 0,             -- position in chips/sections, low first
    created_at   TEXT    NOT NULL
);

-- song_tags (v2): which songs carry which tags.
CREATE TABLE song_tags (
    song_id  INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (song_id, tag_id)
);
CREATE INDEX idx_song_tags_tag ON song_tags(tag_id);

-- ---------------------------------------------------------------------
-- score_versions: history of score edits. Every editor Save copies the
-- previous score to songs/<id>/versions/<timestamp>.musicxml and adds a
-- row here, so any version can be restored.
-- ---------------------------------------------------------------------
CREATE TABLE score_versions (
    id          INTEGER PRIMARY KEY,
    song_id     INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    path        TEXT    NOT NULL,              -- relative, e.g. 'songs/3/versions/20261129-180412.musicxml'
    note        TEXT,                          -- what changed, e.g. 'fixed m.7 rhythm'
    created_at  TEXT    NOT NULL
);
CREATE INDEX idx_score_versions_song ON score_versions(song_id);

-- ---------------------------------------------------------------------
-- annotations: marks drawn on the score (fingerings, bowings, text...).
-- They never change the MusicXML; they sit on a layer.
--   layer 'teacher' -> profile_id NULL (shared teacher marks)
--   layer 'mine'    -> profile_id = whose marks
-- Anchored to a Verovio/MusicXML note id, or to a whole measure.
-- ---------------------------------------------------------------------
CREATE TABLE annotations (
    id          INTEGER PRIMARY KEY,
    song_id     INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    profile_id  INTEGER REFERENCES profiles(id) ON DELETE CASCADE,
    layer       TEXT    NOT NULL CHECK (layer IN ('teacher', 'mine')),
    note_id     TEXT,                          -- stable note id from the score, or NULL
    measure     INTEGER,                       -- measure number (1-based), or NULL
    type        TEXT    NOT NULL,              -- e.g. 'fingering', 'bowing', 'text', 'string'
    payload     TEXT    NOT NULL DEFAULT '{}', -- JSON details, e.g. '{"finger": 2}'
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    CHECK (note_id IS NOT NULL OR measure IS NOT NULL),
    CHECK ((layer = 'teacher' AND profile_id IS NULL) OR (layer = 'mine' AND profile_id IS NOT NULL))
);
CREATE INDEX idx_annotations_song ON annotations(song_id);

-- ---------------------------------------------------------------------
-- highlights: filled bands over a measure range ("work on this").
-- They feed the problem-spot list.
-- ---------------------------------------------------------------------
CREATE TABLE highlights (
    id             INTEGER PRIMARY KEY,
    song_id        INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    profile_id     INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    measure_start  INTEGER NOT NULL,           -- first measure (1-based, inclusive)
    measure_end    INTEGER NOT NULL,           -- last measure (inclusive)
    label          TEXT,                       -- e.g. 'shift to 3rd'
    resolved       INTEGER NOT NULL DEFAULT 0, -- 1 = fixed, hidden from problem spots
    created_at     TEXT    NOT NULL,
    resolved_at    TEXT,
    CHECK (measure_end >= measure_start)
);
CREATE INDEX idx_highlights_song ON highlights(song_id);

-- ---------------------------------------------------------------------
-- recordings: saved audio takes (FLAC in recordings/<song_id>/).
--   kind 'teacher'     -> profile_id NULL
--   kind 'playthrough' -> profile_id = who played
-- Monitor mode never creates rows (nothing saved).
-- ---------------------------------------------------------------------
CREATE TABLE recordings (
    id              INTEGER PRIMARY KEY,
    song_id         INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    profile_id      INTEGER REFERENCES profiles(id) ON DELETE CASCADE,
    kind            TEXT    NOT NULL CHECK (kind IN ('teacher', 'playthrough')),
    path            TEXT    NOT NULL,          -- relative, e.g. 'recordings/3/12.flac'
    duration_s      REAL,                      -- length in seconds
    tempo_bpm       REAL,                      -- metronome tempo during the take, if any
    sample_rate_hz  INTEGER,                   -- e.g. 48000
    measure_start   INTEGER,                   -- first measure played (NULL = whole piece)
    measure_end     INTEGER,                   -- last measure played
    starred         INTEGER NOT NULL DEFAULT 0,-- 1 = favourite / keep
    note            TEXT,
    created_at      TEXT    NOT NULL,
    CHECK ((kind = 'teacher' AND profile_id IS NULL) OR (kind = 'playthrough' AND profile_id IS NOT NULL))
);
CREATE INDEX idx_recordings_song ON recordings(song_id);

-- ---------------------------------------------------------------------
-- analyses: results of Review (Python) analysis of one recording.
-- Small summary here for lists; the big per-note detail is a JSON file.
-- A recording can be re-analysed (new algorithm), so several rows are allowed.
-- ---------------------------------------------------------------------
CREATE TABLE analyses (
    id              INTEGER PRIMARY KEY,
    recording_id    INTEGER NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    summary         TEXT    NOT NULL DEFAULT '{}',
                    -- JSON, e.g. {"in_tune_pct": 82, "avg_cents": 6.1,
                    --             "on_beat_pct": 74, "vibrato_rate_hz": 5.4}
    detail_path     TEXT,                      -- relative, e.g. 'analysis/12.json'
    algo_version    TEXT,                      -- which analysis code made it, e.g. '0.1'
    created_at      TEXT    NOT NULL
);
CREATE INDEX idx_analyses_recording ON analyses(recording_id);

-- ---------------------------------------------------------------------
-- lesson_notes: what the teacher said. song_id NULL = general note.
-- ---------------------------------------------------------------------
CREATE TABLE lesson_notes (
    id          INTEGER PRIMARY KEY,
    profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE, -- whose lesson
    song_id     INTEGER REFERENCES songs(id) ON DELETE SET NULL,
    date        TEXT    NOT NULL,              -- lesson day 'YYYY-MM-DD'
    author      TEXT,                          -- e.g. 'Teacher', 'Me'
    text        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);
CREATE INDEX idx_lesson_notes_song ON lesson_notes(song_id);

-- ---------------------------------------------------------------------
-- goals: things to work toward, often from a lesson.
-- ---------------------------------------------------------------------
CREATE TABLE goals (
    id                INTEGER PRIMARY KEY,
    profile_id        INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    text              TEXT    NOT NULL,        -- short goal, e.g. 'clean shift m.13'
    detail            TEXT,
    from_lesson_date  TEXT,                    -- 'YYYY-MM-DD' of the lesson it came from
    done              INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT    NOT NULL,
    done_at           TEXT
);

-- ---------------------------------------------------------------------
-- log_entries: practice log. HONOR SYSTEM — typed in by the player,
-- fully editable, never auto-tracked.
-- ---------------------------------------------------------------------
CREATE TABLE log_entries (
    id          INTEGER PRIMARY KEY,
    profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    date        TEXT    NOT NULL,              -- practice day 'YYYY-MM-DD'
    minutes     INTEGER NOT NULL CHECK (minutes >= 0),
    items       TEXT    NOT NULL DEFAULT '[]', -- JSON list of worked-on chips,
                                               -- e.g. [{"song_id": 3}, {"topic": "vibrato"}]
    note        TEXT,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX idx_log_entries_profile_date ON log_entries(profile_id, date);

-- ---------------------------------------------------------------------
-- exercise_results: one row per finished exercise (Tone, Tuning, Rhythm).
-- ---------------------------------------------------------------------
CREATE TABLE exercise_results (
    id             INTEGER PRIMARY KEY,
    profile_id     INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    exercise_type  TEXT    NOT NULL CHECK (exercise_type IN ('tone', 'tuning', 'rhythm')),
    song_id        INTEGER REFERENCES songs(id) ON DELETE SET NULL, -- if pattern came from a song
    params         TEXT    NOT NULL DEFAULT '{}', -- JSON inputs, e.g. {"note": "A4", "beats": 8}
    result         TEXT    NOT NULL DEFAULT '{}', -- JSON outcome, e.g. {"in_tune_pct": 90}
    created_at     TEXT    NOT NULL
);
CREATE INDEX idx_exercise_results_profile ON exercise_results(profile_id, exercise_type);

-- ---------------------------------------------------------------------
-- song_activity: last time each profile opened a song, and where.
-- Powers "Continue" on the Library and "Last played" column.
-- (Added beyond the v1 sketch in project.md.)
-- ---------------------------------------------------------------------
CREATE TABLE song_activity (
    profile_id      INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    song_id         INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    last_opened_at  TEXT    NOT NULL,
    last_measure    INTEGER,                   -- where the playhead was, to resume
    PRIMARY KEY (profile_id, song_id)
);

-- ---------------------------------------------------------------------
-- v2 default tags (same rows as migrations/002_tags_archive.sql).
-- ---------------------------------------------------------------------
-- Default tags (sort_order spaced by 10 so new ones can slot between).
INSERT INTO tags (name, description, sort_order, created_at) VALUES
    ('Lessons',             'Lesson pieces and studies (études)',          10, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Performance',         'Recital, concert and audition pieces',        20, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Scales & arpeggios',  'Scales, arpeggios, thirds, octaves',          30, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Technique',           'Shifting, bowing, double stops, vibrato drills', 40, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Orchestra & ensemble','Parts for orchestra, quartet and other groups', 50, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Sight-reading',       'Music for reading practice',                  60, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')),
    ('Theory & ear',        'Theory, intervals, ear training',             70, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'));
