from dataclasses import dataclass


@dataclass
class CredenciaisLogin:
    usuario: str
    senha: str


@dataclass
class UsuarioLogado:
    token: str
    ID_USUARIO: int
    NOME_USUARIO: str
