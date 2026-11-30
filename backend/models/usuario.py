from dataclasses import dataclass
from typing import Optional


@dataclass
class Usuario:
    ID_USUARIO: int = 0
    LOGIN: str = ""
    NOME_USUARIO: str = ""
    ATIVO: int = 1
    # Obrigatória no cadastro; na edição, vazia = mantém a senha atual.
    SENHA: Optional[str] = None


@dataclass
class TrocaSenha:
    SENHA_ATUAL: str = ""
    NOVA_SENHA: str = ""
