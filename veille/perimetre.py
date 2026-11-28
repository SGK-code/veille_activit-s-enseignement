"""Filtre de pertinence : ne garder que ce qui concerne l'employeur décrit dans perimetre.toml.

- Articles du Code du travail : filtre par début de numéro (partie / livre / titre).
- Textes du JO : liste d'autorisation des conventions collectives (IDCC), mots-clés par population,
  mots d'exclusion ; puis vérification sur le contenu du texte.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None


def norm(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower().replace("’", "'").replace("\xa0", " "))


def _pattern(keyword: str) -> re.Pattern:
    k = norm(keyword).strip()
    star = k.endswith("*")
    k = k.rstrip("*")
    return re.compile(r"(?<![a-z0-9])" + re.escape(k) + ("" if star else r"(?![a-z0-9])"))


def article_prefix(num: str | None) -> str | None:
    m = re.match(r"^\s*[LRDA]\*?\s*\.?\s*(\d+)", num or "")
    return m.group(1) if m else None


_BRANCH_MARKERS = [_pattern(k) for k in (
    "convention collective", "conventions collectives", "accord professionnel", "accords professionnels",
    "avenant*", "elargissement", "fusion des champs", "agrement*", "accords collectifs", "accord collectif",
)]
_IDCC = re.compile(r"\(\s*n[°o]\s*(\d{3,4})\s*\)|idcc\s*(\d{3,4})")


@dataclass
class Perimetre:
    description: str | None = None
    garder: list[str] = field(default_factory=list)
    exclure: list[str] = field(default_factory=list)
    etiquettes: dict[str, str] = field(default_factory=dict)
    idcc: list[str] = field(default_factory=list)
    intitules: list[str] = field(default_factory=list)
    populations: dict[str, list[re.Pattern]] = field(default_factory=dict)
    exclusions: list[tuple[str, re.Pattern]] = field(default_factory=list)
    toujours: list[tuple[str, re.Pattern]] = field(default_factory=list)
    min_mots_contenu: int = 2
    actif: bool = True

    # ------------------------------------------------------------------ chargement
    @classmethod
    def load(cls, path: Path | None, extra_exclusions: list[str] = ()) -> "Perimetre":
        if not path or not path.exists() or tomllib is None:
            p = cls(actif=False)
            p.exclusions = [(k, _pattern(k)) for k in extra_exclusions]
            return p
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        code = data.get("code_du_travail", {})
        excl = data.get("exclusions", {})
        pops = {}
        for key, pop in (data.get("populations") or {}).items():
            pops[pop.get("etiquette") or key] = [_pattern(k) for k in pop.get("mots_cles", [])]
        return cls(
            description=(data.get("profil") or {}).get("description"),
            garder=[str(x) for x in code.get("garder", [])],
            exclure=[str(x) for x in code.get("exclure", [])],
            etiquettes={str(k): v for k, v in (code.get("etiquettes") or {}).items()},
            idcc=[str(x) for x in (data.get("branches") or {}).get("idcc", [])],
            intitules=[norm(x) for x in (data.get("branches") or {}).get("intitules", [])],
            populations=pops,
            exclusions=[(k, _pattern(k)) for k in list(excl.get("mots_cles", [])) + list(extra_exclusions)],
            toujours=[(k, _pattern(k)) for k in excl.get("toujours", [])],
            min_mots_contenu=int((data.get("jorf") or {}).get("min_mots_contenu", 2)),
        )

    # ------------------------------------------------------------------ Code du travail
    @staticmethod
    def _longest(prefix: str, candidates) -> str:
        return max((c for c in candidates if prefix.startswith(c)), key=len, default="")

    def article_in_scope(self, num: str) -> bool:
        if not self.actif or not self.garder:
            return True
        prefix = article_prefix(num)
        if prefix is None:
            return True
        keep, drop = self._longest(prefix, self.garder), self._longest(prefix, self.exclure)
        return bool(keep) and len(keep) > len(drop)

    def article_label(self, num: str) -> str | None:
        prefix = article_prefix(num)
        if not prefix:
            return None
        best = self._longest(prefix, self.etiquettes)
        return self.etiquettes.get(best) if best else None

    def split_articles(self, changes: list[dict]) -> tuple[list[dict], list[dict]]:
        kept, out = [], []
        for ch in changes:
            (kept if self.article_in_scope(ch["num"]) else out).append(ch)
            if self.actif:
                ch["tags"] = [t for t in [self.article_label(ch["num"])] if t]
        return kept, out

    # ------------------------------------------------------------------ Journal officiel
    def tags_in(self, text: str) -> dict[str, int]:
        n = norm(text)
        found = {}
        for label, patterns in self.populations.items():
            hits = sum(1 for p in patterns if p.search(n))
            if hits:
                found[label] = hits
        return found

    def classify_title(self, title: str) -> tuple[bool, str | None, list[str]]:
        """(garder ?, raison si écarté, étiquettes trouvées dans le titre)."""
        n = norm(title)
        for word, pat in self.toujours:
            if pat.search(n):
                return False, f"mot exclu : « {word} »", []
        tags = list(self.tags_in(title))
        if not self.actif:
            for word, pat in self.exclusions:
                if pat.search(n):
                    return False, f"mot exclu : « {word} »", []
            return True, None, []
        if any(p.search(n) for p in _BRANCH_MARKERS):
            nums = [a or b for a, b in _IDCC.findall(n)]
            if nums:
                mine = [x for x in nums if x in self.idcc]
                if mine:
                    return True, None, [f"Branche {x}" for x in mine] + tags
                return False, f"autre branche (n° {', '.join(nums)})", []
            if any(i in n for i in self.intitules):
                return True, None, ["Ma branche"] + tags
            if "interprofessionnel" in n:
                return True, None, ["Interprofessionnel"] + tags
            if not tags:
                return False, "texte de branche hors de tes conventions", []
        if not tags:
            for word, pat in self.exclusions:
                if pat.search(n):
                    return False, f"mot exclu : « {word} »", []
        return True, None, tags

    def classify_content(self, title: str, content: str, title_tags: list[str]) -> tuple[bool, str | None, list[str]]:
        """Deuxième passage, sur le contenu complet du texte (seulement si le titre n'a rien donné)."""
        if not self.actif or title_tags:
            return True, None, title_tags
        found = self.tags_in(content)
        if sum(found.values()) >= self.min_mots_contenu:
            return True, None, sorted(found, key=found.get, reverse=True)[:3]
        return False, "aucun sujet RIVP repéré dans le texte", []


IMPACT = re.compile(r"impact[^:\n]*:\s*\**\s*(fort|moyen|faible|aucun)", re.I)


def parse_impact(summary: str | None) -> str | None:
    m = IMPACT.search(summary or "")
    return m.group(1).capitalize() if m else None


def of(cfg) -> Perimetre:
    """Périmètre de la config, ou un périmètre inactif (tout garder sauf JORF_EXCLURE)."""
    return getattr(cfg, "perimetre", None) or Perimetre.load(None, getattr(cfg, "jorf_exclude", []) or [])
