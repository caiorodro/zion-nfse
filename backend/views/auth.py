"""Regra de negócio de autenticação."""

from fastapi import HTTPException, status

from base.authentication import gerar_token, verificar_senha
from infra.repositories.usuarioRepository import UsuarioRepository
from models.auth import CredenciaisLogin, UsuarioLogado


class Auth:
    def __init__(self):
        self._usuarios = UsuarioRepository()

    def login(self, credenciais: CredenciaisLogin) -> dict:
        usuario = self._usuarios.buscar_por_login((credenciais.usuario or "").strip())

        if usuario is None or not verificar_senha(credenciais.senha, usuario.SENHA):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Usuário ou senha inválidos.",
            )

        if int(usuario.ATIVO or 0) != 1:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Usuário inativo."
            )

        return UsuarioLogado(
            token=gerar_token(usuario.ID_USUARIO, usuario.NOME_USUARIO or ""),
            ID_USUARIO=usuario.ID_USUARIO,
            NOME_USUARIO=usuario.NOME_USUARIO or "",
        ).__dict__

    def me(self, id_usuario: int) -> dict:
        usuario = self._usuarios.buscar_por_id(id_usuario)
        if usuario is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Usuário não encontrado."
            )
        return UsuarioLogado(
            token="", ID_USUARIO=usuario.ID_USUARIO, NOME_USUARIO=usuario.NOME_USUARIO or ""
        ).__dict__
