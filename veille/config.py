"""Configuration : tout passe par des variables d'environnement (ou un fichier .env en local)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .perimetre import Perimetre

try:  # en local on lit .env ; sur GitHub Actions les secrets sont déjà dans l'environnement
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent
CODE_DU_TRAVAIL = "LEGITEXT000006072050"


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = _env(name)
    if not raw:
        return default
    return [x.strip() for x in raw.split("|") if x.strip()]


@dataclass
class LLMProvider:
    name: str
    base_url: str
    api_key: str
    model: str


@dataclass
class Config:
    piste_client_id: str | None
    piste_client_secret: str | None
    piste_sandbox: bool
    code_id: str
    providers: list[LLMProvider]
    focus: str
    jorf_phrases: list[str]
    jorf_exclude: list[str]
    max_llm_calls: int
    max_article_changes: int
    smtp_host: str | None
    smtp_port: int
    smtp_user: str | None
    smtp_password: str | None
    mail_to: list[str]
    mail_from: str | None
    site_url: str | None
    future_horizon_days: int = 1095
    reminder_days: int = 14
    upcoming_backfill: int = 10  # échéances déjà connues mais sans résumé, résumées en plus à chaque passage
    perimetre: Perimetre | None = None
    data_dir: Path = field(default_factory=lambda: ROOT / "data")
    reports_dir: Path = field(default_factory=lambda: ROOT / "reports")
    docs_dir: Path = field(default_factory=lambda: ROOT / "docs")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "veille.db"


def _providers(prefix: str, name: str) -> list[LLMProvider]:
    """Un fournisseur par modèle : *_MODEL peut lister plusieurs modèles séparés par des virgules,
    essayés dans l'ordre (ex. « gemini-3.8-flash,gemini-3.5-flash » : le 2e prend le relais si le 1er sature)."""
    base = _env(f"{prefix}_BASE_URL")
    key = _env(f"{prefix}_API_KEY")
    models = [m.strip() for m in (_env(f"{prefix}_MODEL") or "").split(",") if m.strip()]
    if not (base and key):
        return []
    return [LLMProvider(name=f"{name} ({m})", base_url=base.rstrip("/"), api_key=key, model=m) for m in models]


def load_config() -> Config:
    perim_path = Path(_env("PERIMETRE", str(ROOT / "perimetre.toml")))
    if not perim_path.is_absolute():
        perim_path = ROOT / perim_path
    # JORF_EXCLURE (s'il est défini) s'ajoute aux exclusions du fichier de périmètre
    perimetre = Perimetre.load(perim_path, _env_list("JORF_EXCLURE", []))
    providers = _providers("LLM", "principal") + _providers("LLM_FALLBACK", "secours")
    return Config(
        piste_client_id=_env("PISTE_CLIENT_ID"),
        piste_client_secret=_env("PISTE_CLIENT_SECRET"),
        piste_sandbox=_env("PISTE_SANDBOX", "false").lower() in ("1", "true", "yes", "oui"),
        code_id=_env("CODE_ID", CODE_DU_TRAVAIL),
        providers=providers,
        focus=perimetre.description or _env(
            "VEILLE_FOCUS",
            "un service RH d'entreprise, avec une attention particulière à la formation professionnelle",
        ),
        jorf_phrases=_env_list("JORF_PHRASES", ["code du travail"]),
        jorf_exclude=_env_list(
            "JORF_EXCLURE",
            [
                "portant nomination",
                "cessation de fonctions",
                "délégation de signature",
                "liste d'aptitude",
                "tableau d'avancement",
                "admission à la retraite",
                "portant affectation",
                "inscription au tableau",
                # extensions et agréments d'accords de branche : très nombreux, rarement utiles
                # (retire ces lignes via JORF_EXCLURE si tu suis une branche précise)
                "portant extension",
                "portant agrément",
                "relatif à l'agrément",
                "portant élargissement",
            ],
        ),
        max_llm_calls=int(_env("MAX_LLM_CALLS", "40")),
        max_article_changes=int(_env("MAX_ARTICLE_CHANGES", "300")),
        smtp_host=_env("SMTP_HOST"),
        smtp_port=int(_env("SMTP_PORT", "465")),
        smtp_user=_env("SMTP_USER"),
        smtp_password=_env("SMTP_PASSWORD"),
        mail_to=[x.strip() for x in (_env("MAIL_TO") or "").replace("|", ",").split(",") if x.strip()],
        mail_from=_env("MAIL_FROM"),
        site_url=(_env("SITE_URL") or "").rstrip("/") or None,
        future_horizon_days=int(_env("FUTURE_HORIZON_DAYS", "1095")),
        reminder_days=int(_env("REMINDER_DAYS", "14")),
        upcoming_backfill=int(_env("RATTRAPAGE_A_VENIR", "10")),
        perimetre=perimetre if perimetre.actif else None,
    )
