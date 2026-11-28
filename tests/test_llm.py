"""Chaîne de modèles : bascule rapide quand un modèle est saturé, mise de côté après 2 échecs."""
import requests

import veille.llm as llm_mod
from veille.config import LLMProvider
from veille.llm import LLM


class Resp:
    def __init__(self, status, content=None):
        self.status_code = status
        self.headers = {}
        self._content = content
        self.text = "" if content else "saturé"

    def json(self):
        return {"choices": [{"message": {"content": self._content}, "finish_reason": "stop"}]}


def chain():
    base = "https://generativelanguage.googleapis.com/v1beta/openai"
    return [LLMProvider(f"secours ({m})", base, "k", m) for m in ("rapide", "secours", "dernier")]


def test_bascule_sur_le_modele_suivant(monkeypatch):
    calls = []

    def fake_post(url, json, **kw):
        calls.append(json["model"])
        if json["model"] == "rapide":
            return Resp(503)
        return Resp(200, f"réponse de {json['model']}")

    monkeypatch.setattr(llm_mod.requests, "post", fake_post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    llm = LLM(chain())
    assert llm.chat("s", "u") == "réponse de secours"
    assert calls == ["rapide", "secours"]  # un seul essai sur le modèle saturé
    assert llm.chat("s", "u") == "réponse de secours"
    # 2 échecs de suite : le modèle saturé est mis de côté pour le reste du passage
    assert [p.model for p in llm.providers] == ["secours", "dernier"]
    assert llm.used == {"secours": 2}


def test_delai_depasse_puis_dernier_modele(monkeypatch):
    def fake_post(url, json, **kw):
        if json["model"] in ("rapide", "secours"):
            raise requests.Timeout("trop long")
        return Resp(200, "ok")

    monkeypatch.setattr(llm_mod.requests, "post", fake_post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    llm = LLM(chain())
    assert llm.chat("s", "u") == "ok"


def test_marge_de_reflexion_pour_gemini(monkeypatch):
    seen = {}

    def fake_post(url, json, **kw):
        seen["max_tokens"] = json["max_tokens"]
        return Resp(200, "ok")

    monkeypatch.setattr(llm_mod.requests, "post", fake_post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    LLM(chain()).chat("s", "u", max_tokens=1500)
    assert seen["max_tokens"] == 1500 + llm_mod.THINKING_HEADROOM
