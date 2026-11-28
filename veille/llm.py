"""Client LLM générique (API compatible OpenAI) : Mistral, Gemini, OpenRouter, Groq…

Une chaîne de fournisseurs/modèles essayés dans l'ordre. Si l'un est saturé (503, 429, délai
dépassé), on passe vite au suivant ; s'il échoue deux fois de suite, il est mis de côté pour le
reste du passage. Si tous échouent, le rapport est quand même produit, simplement sans synthèse.
"""
from __future__ import annotations

import time

import requests

from .config import LLMProvider

THINKING_HEADROOM = 4000  # les modèles Gemini « qui réfléchissent » comptent leur réflexion dans max_tokens
MAX_STRIKES = 2


class LLM:
    def __init__(self, providers: list[LLMProvider], max_calls: int = 40, timeout: int = 90):
        self.providers = list(providers)
        self.max_calls = max_calls
        self.timeout = timeout
        self.calls = 0
        self.errors: list[str] = []
        self.used: dict[str, int] = {}  # modèle -> nombre de réponses
        self._strikes: dict[str, int] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.providers) and self.calls < self.max_calls

    def _drop(self, p: LLMProvider) -> None:
        if p in self.providers and len(self.providers) > 1:
            self.providers.remove(p)

    def _strike(self, p: LLMProvider, msg: str) -> None:
        self.errors.append(f"{p.name}: {msg}")
        self._strikes[p.name] = self._strikes.get(p.name, 0) + 1
        if self._strikes[p.name] >= MAX_STRIKES:
            self._drop(p)  # saturé ou trop lent : on n'insiste pas pendant ce passage

    def chat(self, system: str, user: str, max_tokens: int = 1500) -> str | None:
        if not self.enabled:
            return None
        for p in list(self.providers):
            last = p is self.providers[-1]
            tokens = max_tokens + (THINKING_HEADROOM if "googleapis.com" in p.base_url else 0)
            # le dernier de la chaîne a droit à plus d'essais : il n'y a personne derrière
            for attempt in range(3 if last else 1):
                try:
                    r = requests.post(
                        f"{p.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {p.api_key}",
                            "Content-Type": "application/json",
                            "X-Title": "veille-code-travail",
                        },
                        json={
                            "model": p.model,
                            "temperature": 0.1,
                            "max_tokens": tokens,
                            "messages": [
                                {"role": "system", "content": system},
                                {"role": "user", "content": user},
                            ],
                        },
                        timeout=self.timeout,
                    )
                except requests.RequestException as e:
                    self._strike(p, f"pas de réponse ({type(e).__name__})")
                    if last:
                        time.sleep(3)
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    self._strike(p, f"HTTP {r.status_code} (saturé)")
                    if last:
                        wait = int(r.headers.get("retry-after", 0) or 0) or 5 * (attempt + 1)
                        time.sleep(min(wait, 60))
                    continue
                if r.status_code >= 400:
                    self.errors.append(f"{p.name}: HTTP {r.status_code} {r.text[:200]}")
                    if r.status_code in (401, 402, 403, 404):
                        self._drop(p)  # clé refusée, pas d'abonnement ou modèle inconnu : inutile de réessayer
                    break
                try:
                    choice = r.json()["choices"][0]
                    content = choice["message"]["content"]
                except (KeyError, IndexError, ValueError, TypeError):
                    self.errors.append(f"{p.name}: réponse inattendue {r.text[:200]}")
                    break
                if choice.get("finish_reason") == "length":
                    self.errors.append(f"{p.name}: réponse coupée (limite de longueur atteinte)")
                self._strikes[p.name] = 0
                self.calls += 1
                self.used[p.model] = self.used.get(p.model, 0) + 1
                time.sleep(1.1)  # politesse vis-à-vis des quotas gratuits
                content = (content or "").strip()
                if content:
                    return content
                break  # réponse vide : on tente le modèle suivant
        return None
