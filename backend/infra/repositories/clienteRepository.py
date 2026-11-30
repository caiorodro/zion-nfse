"""Acesso a dados da tabela tb_cliente."""

from types import SimpleNamespace
from typing import List, Optional

from infra import db

_CAMPOS = (
    "RAZAO_SOCIAL", "NOME_FANTASIA", "CNPJ", "ENDERECO", "NUMERO_ENDERECO",
    "COMPLEMENTO", "BAIRRO", "CEP", "MUNICIPIO", "COD_MUNICIPIO", "UF",
    "EMAIL", "TELEFONE", "ORIGEM",
)

_COLUNAS = "ID_CLIENTE, " + ", ".join(_CAMPOS) + ", CRIADO_EM, ATUALIZADO_EM"


def _filtro_busca(texto: str):
    """Cada termo separado por espaço precisa casar (AND) em razão social,
    nome fantasia ou CNPJ — mesmo estilo de busca do Zion Adm."""
    sql = ""
    params: list = []
    for termo in (texto or "").split():
        sql += " AND (RAZAO_SOCIAL LIKE %s OR NOME_FANTASIA LIKE %s OR CNPJ LIKE %s)"
        like = f"%{termo}%"
        params += [like, like, like]
    return sql, params


class ClienteRepository:
    def contar(self, texto: str = "") -> int:
        filtro, params = _filtro_busca(texto)
        sql = "SELECT COUNT(*) AS TOTAL FROM tb_cliente WHERE 1 = 1" + filtro
        return int(db.query_one(sql, tuple(params))["TOTAL"])

    def listar(self, texto: str = "", limite: int = 50, offset: int = 0) -> List[SimpleNamespace]:
        filtro, params = _filtro_busca(texto)
        sql = (
            f"SELECT {_COLUNAS} FROM tb_cliente WHERE 1 = 1"
            + filtro
            + " ORDER BY RAZAO_SOCIAL LIMIT %s OFFSET %s"
        )
        params += [int(limite), int(offset)]
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def buscar(self, id_cliente: int) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS} FROM tb_cliente WHERE ID_CLIENTE = %s"
        return db.query_one(sql, (id_cliente,), map_cls=SimpleNamespace)

    def buscar_por_documento(self, documento: str) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS} FROM tb_cliente WHERE CNPJ = %s LIMIT 1"
        return db.query_one(sql, (documento,), map_cls=SimpleNamespace)

    def buscar_sem_documento_por_nome(self, nome: str) -> Optional[SimpleNamespace]:
        """Cliente cadastrado só pelo nome (ex.: importado do CSV do Cora)."""
        sql = (
            f"SELECT {_COLUNAS} FROM tb_cliente "
            "WHERE (CNPJ IS NULL OR CNPJ = '') AND UPPER(RAZAO_SOCIAL) = UPPER(%s) "
            "ORDER BY ID_CLIENTE LIMIT 1"
        )
        return db.query_one(sql, (nome,), map_cls=SimpleNamespace)

    def definir_documento(self, id_cliente: int, documento: str, agora) -> None:
        db.execute(
            "UPDATE tb_cliente SET CNPJ = %s, ATUALIZADO_EM = %s WHERE ID_CLIENTE = %s",
            (documento, agora, id_cliente),
        )

    def documento_em_uso(self, documento: str, ignorar_id: int = 0) -> bool:
        row = db.query_one(
            "SELECT 1 AS X FROM tb_cliente WHERE CNPJ = %s AND ID_CLIENTE <> %s",
            (documento, ignorar_id),
        )
        return row is not None

    def tem_conta(self, id_cliente: int) -> bool:
        row = db.query_one(
            "SELECT 1 AS X FROM tb_conta WHERE ID_CLIENTE = %s LIMIT 1", (id_cliente,)
        )
        return row is not None

    def tem_nfse(self, id_cliente: int) -> bool:
        row = db.query_one(
            "SELECT 1 AS X FROM tb_nfse WHERE ID_CLIENTE = %s LIMIT 1", (id_cliente,)
        )
        return row is not None

    def inserir(self, dados: dict, agora) -> int:
        colunas = ", ".join(_CAMPOS) + ", CRIADO_EM, ATUALIZADO_EM"
        marcadores = ", ".join(["%s"] * (len(_CAMPOS) + 2))
        sql = f"INSERT INTO tb_cliente ({colunas}) VALUES ({marcadores})"
        return db.execute(sql, tuple(dados[c] for c in _CAMPOS) + (agora, agora))

    def atualizar(self, id_cliente: int, dados: dict, agora) -> None:
        # ORIGEM não muda na edição: registra de onde o cliente veio.
        campos = [c for c in _CAMPOS if c != "ORIGEM"]
        atribuicoes = ", ".join(f"{c} = %s" for c in campos)
        sql = f"UPDATE tb_cliente SET {atribuicoes}, ATUALIZADO_EM = %s WHERE ID_CLIENTE = %s"
        db.execute(sql, tuple(dados[c] for c in campos) + (agora, id_cliente))

    def deletar(self, id_cliente: int) -> None:
        db.execute("DELETE FROM tb_cliente WHERE ID_CLIENTE = %s", (id_cliente,))
