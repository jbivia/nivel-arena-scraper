"""Reconcile legacy scrape history with the downloaded card images."""

import logging
from collections import defaultdict

log = logging.getLogger("scraper")


def _matching_card_ids(filename):
    """A variant can also be the literal card ID of a different history row."""
    stem = filename.removesuffix(".jpg")
    yield stem
    base, separator, suffix = stem.rpartition("-")
    if separator and len(suffix) == 2 and suffix.isdecimal():
        yield base


class RepairFilenames:
    """Matches history rows against the images actually present."""

    def __init__(self, downloads_dir, history):
        self.downloads_dir = downloads_dir
        self.history = history

    def execute(self, dry_run=True):
        """Repoint DB rows written before the saved-filename fix.

        Early versions recorded the *source* filename instead of the name the
        image was saved under, so those rows point at files that do not exist.
        A row is only repaired when exactly one unclaimed file on disk matches
        its card_id, so ambiguous variants are left alone.
        """
        rows = self.history.all_entries()

        on_disk = {p.name for p in self.downloads_dir.glob("*.jpg") if p.is_file()}
        claimed = {name for _, _, name in rows if name in on_disk}

        available = defaultdict(set)
        for name in on_disk - claimed:
            for card_id in _matching_card_ids(name):
                available[card_id].add(name)

        ambiguous, unresolved = 0, 0
        updates = []
        for wr_id, card_id, image_filename in rows:
            if image_filename in on_disk:
                continue

            candidates = available.get(card_id, ())
            if len(candidates) == 1:
                new_name = next(iter(candidates))
                log.info("Repair wr_id %s: %r -> %r", wr_id, image_filename, new_name)
                updates.append((new_name, wr_id))
                for matching_id in _matching_card_ids(new_name):
                    available[matching_id].remove(new_name)
            elif len(candidates) > 1:
                log.warning("wr_id %s (%s): %d candidates, leaving alone.", wr_id, card_id, len(candidates))
                ambiguous += 1
            else:
                log.warning("wr_id %s (%s): no matching file on disk.", wr_id, card_id)
                unresolved += 1

        if not dry_run:
            self.history.repoint_filenames(updates)

        repaired = len(updates)
        log.info(
            "%s: %d repaired, %d ambiguous, %d unresolved (of %d rows).",
            "Dry run" if dry_run else "Repair complete",
            repaired,
            ambiguous,
            unresolved,
            len(rows),
        )
        return repaired, ambiguous, unresolved
