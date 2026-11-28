"""Régénère le site (accueil, calendrier, style des rapports) depuis la base, sans appel réseau.
Usage : python -m veille.rebuild_site"""
from __future__ import annotations

from datetime import datetime

from .config import load_config
from .db import DB
from .main import PARIS
from .report import write_calendar, write_site


def main() -> None:
    cfg = load_config()
    today = datetime.now(PARIS).date().isoformat()
    db = DB(cfg.db_path)
    try:
        pending = db.pending_upcoming(today)
    finally:
        db.close()
    write_calendar(cfg.docs_dir, pending, today, cfg.future_horizon_days)
    write_site(cfg.docs_dir, cfg.site_url, pending, today)
    print(f"Site régénéré dans {cfg.docs_dir} ({len(pending)} échéance(s)).")


if __name__ == "__main__":
    main()
