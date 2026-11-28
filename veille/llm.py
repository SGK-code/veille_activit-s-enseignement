"""Client LLM générique (API compatible OpenAI) : Mistral, Gemini, OpenRouter, Groq…

Un fournisseur principal + un de secours. Si les deux échouent, le rapport est
quand même produit, simplement sans synthèse.
"""
from __future__ import annotations

import time

import requests

from .config import LLMProvider


class LLM:
    def __init__(self, providers: list[LLMProvider], max_calls: int = 40, timeout: int = 90):
        self.providers = list(providers)
        self.max_calls = max_calls
        self.timeout = timeout
        self.calls = 0
        self.errors: list[str] = []

    @property
    def enabled(self) -> bool:
        return bool(self.providers) and self.calls < self.max_calls

    def chat(self, system: str, user: str, max_tokens: int = 1500) -> str | None:
        if not self.enabled:
            return None
        for p in list(self.providers):
            for attempt in range(3):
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
                            "max_tokens": max_tokens,
                            "messages": [
                                {"role": "system", "content": system},
                                {"role": "user", "content": user},
                            ],
                        },
                        timeout=self.timeout,
                    )
                except requests.RequestException as e:
                    self.errors.append(f"{p.name}: {e}")
                    time.sleep(3)
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    wait = int(r.headers.get("retry-after", 0) or 0) or 5 * (attempt + 1)
                    time.sleep(min(wait, 60))
                    continue
                if r.status_code >= 400:
                    self.errors.append(f"{p.name}: HTTP {r.status_code} {r.text[:200]}")
                    if r.status_code in (401, 402, 403) and len(self.providers) > 1:
                        self.providers.remove(p)  # clé refusée ou pas d'abonnement : inutile de réessayer ce passage-ci
                    break  # erreur de config : on passe au fournisseur suivant
                try:
                    content = r.json()["choices"][0]["message"]["content"]
                except (KeyError, IndexError, ValueError):
                    self.errors.append(f"{p.name}: réponse inattendue {r.text[:200]}")
                    break
                self.calls += 1
                time.sleep(1.1)  # politesse vis-à-vis des quotas gratuits (Mistral : 1 req/s)
                return (content or "").strip() or None
        return None
