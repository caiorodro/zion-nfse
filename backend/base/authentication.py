"""Autenticação: hash de senha (Werkzeug), token JWT (PyJWT) e a dependency
`usuario_atual` usada pelas rotas protegidas. Mesmo padrão do Zion Adm.
"""

from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from werkzeug.security import check_password_hash, generate_password_hash

from cfg.config import Config

_bearer = HTTPBearer(auto_error=True)

_PREFIXOS_HASH = ("pbkdf2:", "scrypt:", "argon2")


def gerar_hash_senha(senha: str) -> str:
    return generate_password_hash(senha)


def verificar_senha(senha_informada: str, senha_armazenada: str | None) -> bool:
    if senha_armazenada is None:
        return False

    if senha_armazenada.startswith(_PREFIXOS_HASH):
        try:
            return check_password_hash(senha_armazenada, senha_informada)
        except Exception:
            return False

    return senha_informada == senha_armazenada


def gerar_token(id_usuario: int, nome: str) -> str:
    agora = datetime.now(timezone.utc)

    payload = {
        "sub": str(id_usuario),
        "nome": nome,
        "iat": agora,
        "exp": agora + timedelta(days=Config.TOKEN_EXPIRACAO_DIAS),
    }

    return jwt.encode(payload, Config.SECRET_KEY, algorithm=Config.JWT_ALGORITHM)


def decodificar_token(token: str) -> dict:
    try:
        return jwt.decode(token, Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada. Entre novamente.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticação inválido.",
        )


class UsuarioAtual:
    def __init__(self, id_usuario: int, nome: str):
        self.ID_USUARIO = id_usuario
        self.NOME_USUARIO = nome


def usuario_atual(
    credenciais: HTTPAuthorizationCredentials = Depends(_bearer),
) -> UsuarioAtual:
    return validar_token(credenciais.credentials)


def validar_token(token: str) -> UsuarioAtual:
    """Decodifica o JWT e confere se o usuário continua ativo — quem é
    inativado perde o acesso na hora, mesmo com token ainda válido."""
    from infra import db

    payload = decodificar_token(token)
    id_usuario = int(payload.get("sub"))
    row = db.query_one("SELECT ATIVO FROM tb_usuario WHERE ID_USUARIO = %s", (id_usuario,))
    if row is None or int(row["ATIVO"] or 0) != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário inativo. Entre novamente."
        )
    return UsuarioAtual(id_usuario=id_usuario, nome=payload.get("nome") or "")
