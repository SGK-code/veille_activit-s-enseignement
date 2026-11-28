"""Client minimal pour l'API Légifrance exposée sur PISTE (OAuth2 client_credentials)."""
from __future__ import annotations

import time

import requests

API_PATH = "/dila/legifrance/lf-engine-app"


class PisteError(RuntimeError):
    pass


class Piste:
    def __init__(self, client_id: str, client_secret: str, sandbox: bool = False, pause: float = 0.25):
        if not client_id or not client_secret:
            raise PisteError("PISTE_CLIENT_ID / PISTE_CLIENT_SECRET manquants (voir .env.example).")
        prefix = "sandbox-" if sandbox else ""
        self.token_url = f"https://{prefix}oauth.piste.gouv.fr/api/oauth/token"
        self.base = f"https://{prefix}api.piste.gouv.fr{API_PATH}"
        self.client_id = client_id
        self.client_secret = client_secret
        self.pause = pause
        self.session = requests.Session()
        self._token: str | None = None
        self._expires = 0.0

    # --- authentification -------------------------------------------------
    def _token_value(self) -> str:
        if self._token and time.time() < self._expires - 60:
            return self._token
        r = requests.post(
            self.token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "scope": "openid",
            },
            timeout=30,
        )
        if r.status_code != 200:
            raise PisteError(f"Échec OAuth PISTE ({r.status_code}) : {r.text[:300]}")
        data = r.json()
        self._token = data["access_token"]
        self._expires = time.time() + int(data.get("expires_in", 3600))
        return self._token

    # --- requêtes ----------------------------------------------------------
    def _request(self, method: str, path: str, payload: dict | None = None, retries: int = 5):
        last = None
        for attempt in range(retries):
            headers = {"Authorization": f"Bearer {self._token_value()}", "Accept": "application/json"}
            r = self.session.request(method, self.base + path, json=payload, headers=headers, timeout=180)
            time.sleep(self.pause)
            if r.status_code == 401:
                self._token = None
                last = r
                continue
            if r.status_code == 403:
                raise PisteError(
                    "403 : ton application PISTE n'est probablement pas abonnée à l'API Légifrance "
                    "(PISTE > Applications > ton appli > Modifier > cocher 'Légifrance' + accepter les CGU)."
                )
            if r.status_code in (429, 500, 502, 503, 504):
                last = r
                time.sleep(2 ** attempt)
                continue
            if r.status_code >= 400:
                raise PisteError(f"{method} {path} -> {r.status_code} : {r.text[:500]}")
            ctype = r.headers.get("content-type", "")
            return r.json() if "json" in ctype else r.text
        if last is not None and last.status_code == 401:
            raise PisteError(
                f"401 Non autorisé sur {self.base}{path} alors que l'authentification OAuth a réussi.\n"
                f"Réponse du serveur : {last.text[:400]}\n"
                "Causes les plus fréquentes : (1) l'application PISTE n'est pas abonnée à l'API Légifrance "
                "(PISTE > Applications > ton appli > cocher Légifrance, accepter les CGU, enregistrer) ; "
                "(2) identifiants du mauvais environnement : sandbox et production ont des identifiants "
                "distincts, et PISTE_SANDBOX doit correspondre ; (3) l'abonnement vient d'être créé : "
                "attends quelques minutes.")
        raise PisteError(f"{method} {path} : échec après {retries} essais "
                         f"({last.status_code if last is not None else 'pas de réponse'}) "
                         f"{last.text[:300] if last is not None else ''}")

    def post(self, path: str, payload: dict):
        return self._request("POST", path, payload)

    def get(self, path: str):
        return self._request("GET", path)

    # --- endpoints utilisés --------------------------------------------------
    def ping(self) -> str:
        return str(self.get("/consult/ping")).strip()

    def code_toc(self, text_id: str, date: str) -> dict:
        """Table des matières d'un code à une date (versions en vigueur, avec les ids LEGIARTI)."""
        return self.post("/consult/code/tableMatieres", {"textId": text_id, "date": date, "nature": "CODE"})

    def get_article(self, article_id: str) -> dict:
        return self.post("/consult/getArticle", {"id": article_id})

    def search_jorf(self, phrase: str, start: str, end: str, page: int = 1, page_size: int = 100) -> dict:
        return self.post(
            "/search",
            {
                "fond": "JORF",
                "recherche": {
                    "champs": [
                        {
                            "typeChamp": "ALL",
                            "criteres": [{"typeRecherche": "EXACTE", "valeur": phrase, "operateur": "ET"}],
                            "operateur": "ET",
                        }
                    ],
                    "filtres": [{"facette": "DATE_PUBLICATION", "dates": {"start": start, "end": end}}],
                    "pageNumber": page,
                    "pageSize": page_size,
                    "operateur": "ET",
                    "sort": "PUBLICATION_DATE_DESC",
                    "typePagination": "DEFAUT",
                },
            },
        )

    def get_jorf_text(self, cid: str) -> dict:
        return self.post("/consult/jorf", {"textCid": cid})
