-- =====================================================================
-- 003_scan_import.sql — Phase 2a: import PDFs / photos with homr.
--
-- Upgrades an existing version-2 database. schema.sql has the same
-- change for brand-new databases (see migrations/README.md).
--
-- What it adds:
--   songs.my_part_id   which part of a multi-part score is yours
-- =====================================================================

-- MusicXML part id (e.g. 'P1') of the part you play. NULL = the first
-- part. Practice and Review follow this part; the Song screen can show
-- "My part" only or "All parts". Only matters for scores with 2+ parts
-- (e.g. violin + piano). A piano part's two staves count as one part.
ALTER TABLE songs ADD COLUMN my_part_id TEXT;
