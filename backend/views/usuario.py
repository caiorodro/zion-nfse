"""Regra de negócio do cadastro de usuários e da troca de senha.

Não existe exclusão: usuário que sai é inativado (login bloqueado e tokens
já emitidos deixam de valer — ver base.authentication.usuario_atual).
Sempre sobra pelo menos um usuário ativo, e ninguém inativa a si mesmo.
"""

import re

from fastapi import HTTPException, status

from base.authentication import gerar_hash_senha, verificar_senha
from infra.repositories.usuarioRepository import UsuarioRepository
from models.usuario import TrocaSenha, Usuario

_SENHA_MIN = 6
_LOGIN_RE = re.compile(r"^[a-z0-9._@-]{3,50}$")


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _validar_senha(senha: str) -> None:
    if len(senha) < _SENHA_MIN:
        _erro(f"A senha deve ter pelo menos {_SENHA_MIN} caracteres.")
    if len(senha) > 128:
        _erro("Senha longa demais.")


def _publico(r) -> dict:
    return {
        "ID_USUARIO": r.ID_USUARIO,
        "LOGIN": r.LOGIN,
        "NOME_USUARIO": r.NOME_USUARIO or "",
        "ATIVO": int(r.ATIVO or 0),
    }


class UsuarioView:
    def __init__(self):
        self._repo = UsuarioRepository()

    def listar(self, texto: str = "") -> dict:
        itens = [_publico(r) for r in self._repo.listar(texto.strip())]
        return {"itens": itens, "total": len(itens), "pagina": 1, "paginas": 1}

    def buscar(self, id_usuario: int) -> dict:
        r = self._repo.buscar_por_id(id_usuario)
        if r is None:
            _erro("Usuário não encontrado.", status.HTTP_404_NOT_FOUND)
        return _publico(r)

    def salvar(self, u: Usuario, id_logado: int) -> dict:
        login = (u.LOGIN or "").strip().lower()
        nome = (u.NOME_USUARIO or "").strip()[:100]
        ativo = 1 if int(u.ATIVO or 0) == 1 else 0
        senha = u.SENHA or ""

        if not _LOGIN_RE.match(login):
            _erro("Login deve ter de 3 a 50 caracteres: letras minúsculas, números, '.', '_', '-' ou '@'.")
        if not nome:
            _erro("Informe o nome do usuário.")

        outro = self._repo.buscar_por_login(login)
        if outro is not None and outro.ID_USUARIO != (u.ID_USUARIO or 0):
            _erro("Já existe um usuário com esse login.", status.HTTP_409_CONFLICT)

        if not u.ID_USUARIO:
            _validar_senha(senha)
            novo_id = self._repo.inserir(login, gerar_hash_senha(senha), nome, ativo)
            return self.buscar(novo_id)

        atual = self._repo.buscar_por_id(u.ID_USUARIO)
        if atual is None:
            _erro("Usuário não encontrado.", status.HTTP_404_NOT_FOUND)
        if not ativo:
            if u.ID_USUARIO == id_logado:
                _erro("Você não pode inativar o próprio usuário.")
            if self._repo.contar_ativos(exceto_id=u.ID_USUARIO) == 0:
                _erro("É preciso manter pelo menos um usuário ativo.")

        self._repo.atualizar(u.ID_USUARIO, login, nome, ativo)
        if senha:
            _validar_senha(senha)
            self._repo.atualizar_senha(u.ID_USUARIO, gerar_hash_senha(senha))
        return self.buscar(u.ID_USUARIO)

    def trocar_senha(self, id_logado: int, dados: TrocaSenha) -> None:
        r = self._repo.buscar_por_id(id_logado)
        if r is None:
            _erro("Usuário não encontrado.", status.HTTP_404_NOT_FOUND)
        if not verificar_senha(dados.SENHA_ATUAL or "", r.SENHA):
            _erro("Senha atual incorreta.")
        _validar_senha(dados.NOVA_SENHA or "")
        if dados.NOVA_SENHA == dados.SENHA_ATUAL:
            _erro("A nova senha deve ser diferente da atual.")
        self._repo.atualizar_senha(id_logado, gerar_hash_senha(dados.NOVA_SENHA))
