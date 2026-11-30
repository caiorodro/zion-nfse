"""Acesso a dados da tabela tb_recebimento (entradas bancárias: Cora e
InfinitePay). CORA_ID guarda o id da entrada na origem; as da InfinitePay
vêm prefixadas com "IP:" para não colidir."""

from types import SimpleNamespace
from typing import List, Optional

from infra import db

_COLUNAS = (
    "r.ID_RECEBIMENTO, r.ORIGEM, r.CORA_ID, r.CORA_TRANSACAO_ID, r.DATA_RECEBIMENTO, r.VALOR, "
    "r.TIPO_TRANSACAO, r.DESCRICAO, r.NOME_PAGADOR, r.DOC_PAGADOR, r.ID_CLIENTE, "
    "r.ID_NFSE, r.IGNORADO, c.RAZAO_SOCIAL, n.STATUS AS STATUS_NFSE, n.NUMERO_NFSE"
)

_FROM = (
    " FROM tb_recebimento r"
    " LEFT JOIN tb_cliente c ON c.ID_CLIENTE = r.ID_CLIENTE"
    " LEFT JOIN tb_nfse n ON n.ID_NFSE = r.ID_NFSE"
)


class RecebimentoRepository:
    def existe_cora(self, cora_id: str) -> bool:
        row = db.query_one("SELECT 1 AS X FROM tb_recebimento WHERE CORA_ID = %s", (cora_id,))
        return row is not None

    def id_por_externo(self, cora_id: str) -> Optional[int]:
        row = db.query_one(
            "SELECT ID_RECEBIMENTO FROM tb_recebimento WHERE CORA_ID = %s", (cora_id,)
        )
        return row["ID_RECEBIMENTO"] if row else None

    def inserir(self, dados: dict) -> int:
        campos = list(dados)
        sql = (
            f"INSERT INTO tb_recebimento ({', '.join(campos)}) "
            f"VALUES ({', '.join(['%s'] * len(campos))})"
        )
        return db.execute(sql, tuple(dados[c] for c in campos))

    def listar(self, inicio, fim, situacao: str = "", origem: str = "") -> List[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE r.DATA_RECEBIMENTO >= %s AND r.DATA_RECEBIMENTO < %s"
        params: list = [inicio, fim]
        if origem:
            sql += " AND r.ORIGEM = %s"
            params.append(origem)
        if situacao == "pendente":
            sql += " AND r.IGNORADO = 0 AND (r.ID_NFSE IS NULL OR n.STATUS IN (0, 2))"
        elif situacao == "emitida":
            sql += " AND n.STATUS = 1"
        elif situacao == "ignorada":
            sql += " AND r.IGNORADO = 1"
        sql += " ORDER BY r.DATA_RECEBIMENTO DESC, r.ID_RECEBIMENTO DESC"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)

    def buscar(self, id_recebimento: int) -> Optional[SimpleNamespace]:
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE r.ID_RECEBIMENTO = %s"
        return db.query_one(sql, (id_recebimento,), map_cls=SimpleNamespace)

    def definir_ignorado(self, id_recebimento: int, ignorado: int) -> None:
        db.execute(
            "UPDATE tb_recebimento SET IGNORADO = %s WHERE ID_RECEBIMENTO = %s",
            (ignorado, id_recebimento),
        )

    def vincular_cliente(self, id_recebimento: int, id_cliente: int) -> None:
        db.execute(
            "UPDATE tb_recebimento SET ID_CLIENTE = %s WHERE ID_RECEBIMENTO = %s",
            (id_cliente, id_recebimento),
        )

    def sem_cliente_do_documento(self, documento: str) -> List[int]:
        rows = db.query_all(
            "SELECT ID_RECEBIMENTO FROM tb_recebimento WHERE DOC_PAGADOR = %s AND ID_CLIENTE IS NULL",
            (documento,),
        )
        return [r["ID_RECEBIMENTO"] for r in rows]

    def vincular_nfse_in(self, conn, id_recebimento: int, id_nfse) -> None:
        db.execute_in(
            conn,
            "UPDATE tb_recebimento SET ID_NFSE = %s WHERE ID_RECEBIMENTO = %s",
            (id_nfse, id_recebimento),
        )
