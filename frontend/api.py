"""Cliente HTTP do back-end Zion NFS-e (usa `requests`)."""

from typing import Any, Optional
from urllib.parse import urlencode

import requests

from config import API_BASE_URL, BROWSER_API_BASE_URL, HTTP_TIMEOUT
from state import AppState


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class Api:
    def __init__(self, state: AppState):
        self.state = state
        self._s = requests.Session()

    def _headers(self) -> dict:
        if self.state.token:
            return {"Authorization": f"Bearer {self.state.token}"}
        return {}

    def _tratar(self, resp: requests.Response) -> Any:
        if resp.status_code == 204:
            return None

        if resp.status_code == 401:
            self.state.sair()
            raise ApiError(401, "Sessão expirada. Entre novamente.")

        if not resp.ok:
            detalhe = f"Erro {resp.status_code}."
            try:
                corpo = resp.json()
                det = corpo.get("detail")
                if isinstance(det, list):  # erro de validação do FastAPI
                    det = "; ".join(str(d.get("msg", d)) for d in det)
                detalhe = det or detalhe
            except Exception:
                pass
            raise ApiError(resp.status_code, detalhe)

        return resp.json()

    def _req(self, metodo: str, caminho: str, timeout: Optional[int] = None, **kw) -> Any:
        try:
            resp = self._s.request(
                metodo,
                f"{API_BASE_URL}{caminho}",
                headers=self._headers(),
                timeout=timeout or HTTP_TIMEOUT,
                **kw,
            )
        except requests.RequestException as ex:
            raise ApiError(0, f"Sem conexão com o servidor ({ex.__class__.__name__}).")
        return self._tratar(resp)

    def get(self, caminho: str, params: Optional[dict] = None, timeout: Optional[int] = None) -> Any:
        return self._req("GET", caminho, params=params, timeout=timeout)

    def post(self, caminho: str, json: Any = None, params: Optional[dict] = None,
             timeout: Optional[int] = None) -> Any:
        return self._req("POST", caminho, json=json, params=params, timeout=timeout)

    def delete(self, caminho: str, params: Optional[dict] = None) -> Any:
        return self._req("DELETE", caminho, params=params)

    def url_navegador(self, caminho: str, params: Optional[dict] = None) -> str:
        """URL para abrir no navegador (PDF/XML). O token vai na query porque
        o navegador não manda o cabeçalho Authorization."""
        query = {**(params or {}), "t": self.state.token or ""}
        return f"{BROWSER_API_BASE_URL}{caminho}?{urlencode(query)}"

    def login(self, usuario: str, senha: str) -> dict:
        dados = self.post("/auth/login", json={"usuario": usuario, "senha": senha})
        self.state.entrar(dados)
        return dados
