"""Acesso a dados de tb_grupo_conta e tb_subgrupo_conta (plano de contas)."""

from datetime import datetime
from types import SimpleNamespace
from typing import List, Optional

from infra import db


class GrupoContaRepository:
    # --------------------------------------------------------------- grupos
    def listar(self, tipo: str = "", so_ativos: bool = False) -> List[SimpleNamespace]:
        sql = "SELECT ID_GRUPO, NOME, TIPO, ATIVO FROM tb_grupo_conta WHERE 1 = 1"
        params: list = []
        if tipo:
            sql += " AND TIPO IN (%s, 'A')"
            params.append(tipo)
        if so_ativos:
            sql += " AND ATIVO = 1"
        sql += " ORDER BY NOME"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def buscar(self, id_grupo: int) -> Optional[SimpleNamespace]:
        return db.query_one(
            "SELECT ID_GRUPO, NOME, TIPO, ATIVO FROM tb_grupo_conta WHERE ID_GRUPO = %s",
            (id_grupo,), map_cls=SimpleNamespace,
        )

    def nome_em_uso(self, nome: str, tipo: str, ignorar_id: int = 0) -> bool:
        """Mesmo nome não pode se repetir entre grupos que valem para o mesmo tipo."""
        tipos = ["R", "P", "A"] if tipo == "A" else [tipo, "A"]
        marcadores = ", ".join(["%s"] * len(tipos))
        row = db.query_one(
            "SELECT 1 AS X FROM tb_grupo_conta WHERE UPPER(NOME) = UPPER(%s) "
            f"AND TIPO IN ({marcadores}) AND ID_GRUPO <> %s",
            (nome, *tipos, ignorar_id),
        )
        return row is not None

    def inserir(self, nome: str, tipo: str, ativo: int = 1) -> int:
        return db.execute(
            "INSERT INTO tb_grupo_conta (NOME, TIPO, ATIVO, CRIADO_EM) VALUES (%s, %s, %s, %s)",
            (nome, tipo, ativo, datetime.now().replace(microsecond=0)),
        )

    def atualizar(self, id_grupo: int, nome: str, tipo: str, ativo: int) -> None:
        db.execute(
            "UPDATE tb_grupo_conta SET NOME = %s, TIPO = %s, ATIVO = %s WHERE ID_GRUPO = %s",
            (nome, tipo, ativo, id_grupo),
        )

    def deletar(self, id_grupo: int) -> None:
        db.execute("DELETE FROM tb_subgrupo_conta WHERE ID_GRUPO = %s", (id_grupo,))
        db.execute("DELETE FROM tb_grupo_conta WHERE ID_GRUPO = %s", (id_grupo,))

    def grupo_em_uso(self, id_grupo: int) -> bool:
        return db.query_one(
            "SELECT 1 AS X FROM tb_conta WHERE ID_GRUPO = %s LIMIT 1", (id_grupo,)
        ) is not None

    def tipos_em_uso(self, id_grupo: int) -> set:
        rows = db.query_all("SELECT DISTINCT TIPO FROM tb_conta WHERE ID_GRUPO = %s", (id_grupo,))
        return {r["TIPO"] for r in rows}

    def obter_ou_criar(self, nome: str, tipo: str) -> int:
        """Grupo usado nos lançamentos automáticos (NFS-e, banco)."""
        nome = (nome or "").strip().upper()[:60]
        row = db.query_one(
            "SELECT ID_GRUPO FROM tb_grupo_conta WHERE UPPER(NOME) = %s AND TIPO IN (%s, 'A') "
            "ORDER BY ATIVO DESC, ID_GRUPO LIMIT 1",
            (nome, tipo),
        )
        return row["ID_GRUPO"] if row else self.inserir(nome, tipo)

    # ------------------------------------------------------------ subgrupos
    def subgrupos(self, id_grupo: Optional[int] = None) -> List[SimpleNamespace]:
        sql = "SELECT ID_SUBGRUPO, ID_GRUPO, NOME, ATIVO FROM tb_subgrupo_conta"
        params: tuple = ()
        if id_grupo:
            sql += " WHERE ID_GRUPO = %s"
            params = (id_grupo,)
        sql += " ORDER BY NOME"
        return db.query_all(sql, params, map_cls=SimpleNamespace)

    def buscar_subgrupo(self, id_subgrupo: int) -> Optional[SimpleNamespace]:
        return db.query_one(
            "SELECT ID_SUBGRUPO, ID_GRUPO, NOME, ATIVO FROM tb_subgrupo_conta WHERE ID_SUBGRUPO = %s",
            (id_subgrupo,), map_cls=SimpleNamespace,
        )

    def subgrupo_nome_em_uso(self, id_grupo: int, nome: str, ignorar_id: int = 0) -> bool:
        return db.query_one(
            "SELECT 1 AS X FROM tb_subgrupo_conta WHERE ID_GRUPO = %s AND UPPER(NOME) = UPPER(%s) "
            "AND ID_SUBGRUPO <> %s",
            (id_grupo, nome, ignorar_id),
        ) is not None

    def inserir_subgrupo(self, id_grupo: int, nome: str, ativo: int = 1) -> int:
        return db.execute(
            "INSERT INTO tb_subgrupo_conta (ID_GRUPO, NOME, ATIVO, CRIADO_EM) VALUES (%s, %s, %s, %s)",
            (id_grupo, nome, ativo, datetime.now().replace(microsecond=0)),
        )

    def atualizar_subgrupo(self, id_subgrupo: int, nome: str, ativo: int) -> None:
        db.execute(
            "UPDATE tb_subgrupo_conta SET NOME = %s, ATIVO = %s WHERE ID_SUBGRUPO = %s",
            (nome, ativo, id_subgrupo),
        )

    def subgrupo_em_uso(self, id_subgrupo: int) -> bool:
        return db.query_one(
            "SELECT 1 AS X FROM tb_conta WHERE ID_SUBGRUPO = %s LIMIT 1", (id_subgrupo,)
        ) is not None

    def deletar_subgrupo(self, id_subgrupo: int) -> None:
        db.execute("DELETE FROM tb_subgrupo_conta WHERE ID_SUBGRUPO = %s", (id_subgrupo,))
