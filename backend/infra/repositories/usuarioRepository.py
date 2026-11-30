"""Acesso a dados da tabela tb_usuario."""

from types import SimpleNamespace
from typing import Optional

from infra import db

_COLUNAS = "ID_USUARIO, LOGIN, SENHA, NOME_USUARIO, ATIVO"


class UsuarioRepository:
    def buscar_por_login(self, login: str) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS} FROM tb_usuario WHERE LOGIN = %s LIMIT 1"
        return db.query_one(sql, (login,), map_cls=SimpleNamespace)

    def buscar_por_id(self, id_usuario: int) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS} FROM tb_usuario WHERE ID_USUARIO = %s"
        return db.query_one(sql, (id_usuario,), map_cls=SimpleNamespace)

    def listar(self, texto: str = "") -> list:
        sql = "SELECT ID_USUARIO, LOGIN, NOME_USUARIO, ATIVO FROM tb_usuario"
        params: tuple = ()
        if texto:
            sql += " WHERE LOGIN LIKE %s OR NOME_USUARIO LIKE %s"
            params = (f"%{texto}%", f"%{texto}%")
        sql += " ORDER BY ATIVO DESC, NOME_USUARIO, LOGIN"
        return db.query_all(sql, params, map_cls=SimpleNamespace)

    def contar_ativos(self, exceto_id: int = 0) -> int:
        row = db.query_one(
            "SELECT COUNT(*) AS N FROM tb_usuario WHERE ATIVO = 1 AND ID_USUARIO <> %s",
            (exceto_id,),
        )
        return int(row["N"])

    def inserir(self, login: str, senha_hash: str, nome: str, ativo: int) -> int:
        return db.execute(
            "INSERT INTO tb_usuario (LOGIN, SENHA, NOME_USUARIO, ATIVO) VALUES (%s, %s, %s, %s)",
            (login, senha_hash, nome, ativo),
        )

    def atualizar(self, id_usuario: int, login: str, nome: str, ativo: int) -> None:
        db.execute(
            "UPDATE tb_usuario SET LOGIN = %s, NOME_USUARIO = %s, ATIVO = %s WHERE ID_USUARIO = %s",
            (login, nome, ativo, id_usuario),
        )

    def atualizar_senha(self, id_usuario: int, senha_hash: str) -> None:
        db.execute(
            "UPDATE tb_usuario SET SENHA = %s WHERE ID_USUARIO = %s", (senha_hash, id_usuario)
        )
