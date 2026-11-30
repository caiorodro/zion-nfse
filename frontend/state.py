"""Estado da sessão do usuário no front (em memória, por aba do navegador)."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AppState:
    token: Optional[str] = None
    usuario: dict = field(default_factory=dict)

    @property
    def autenticado(self) -> bool:
        return bool(self.token)

    @property
    def nome(self) -> str:
        return self.usuario.get("NOME_USUARIO", "")

    def entrar(self, dados: dict) -> None:
        self.token = dados.get("token")
        self.usuario = dados

    def sair(self) -> None:
        self.token = None
        self.usuario = {}
