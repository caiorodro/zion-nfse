"""Consultas dos relatórios financeiros (DRE e contas por período) sobre tb_conta."""

from types import SimpleNamespace
from typing import List

from infra import db
from infra.repositories.contaRepository import _COLUNAS, _FROM

# Coluna de data usada como base do período no relatório de contas
BASES = {
    "vencimento": "k.DATA_VENCIMENTO",
    "pagamento": "k.DATA_PAGAMENTO",
    "lancamento": "k.DATA_LANCAMENTO",
}

_LIMITE = 5000


class RelatorioRepository:
    def quitadas(self, inicio, fim) -> List[SimpleNamespace]:
        """Contas pagas (crédito e débito) com pagamento dentro do período."""
        sql = (
            f"SELECT {_COLUNAS}{_FROM} "
            "WHERE k.STATUS = 1 AND k.DATA_PAGAMENTO BETWEEN %s AND %s "
            "ORDER BY k.TIPO, k.DATA_PAGAMENTO, k.ID_CONTA"
        )
        return db.query_all(sql, (inicio, fim), map_cls=SimpleNamespace)

    def contas(self, tipo: str, base: str, inicio, fim, situacao: str, hoje,
               id_emitente=None, id_grupo=None) -> List[SimpleNamespace]:
        """`tipo` R, P ou A (ambos); `base` uma das chaves de BASES."""
        coluna = BASES[base]
        sql = f"SELECT {_COLUNAS}{_FROM} WHERE {coluna} BETWEEN %s AND %s"
        params: list = [inicio, fim]
        if tipo in ("R", "P"):
            sql += " AND k.TIPO = %s"
            params.append(tipo)
        if situacao == "aberta":
            sql += " AND k.STATUS = 0"
        elif situacao == "vencida":
            sql += " AND k.STATUS = 0 AND k.DATA_VENCIMENTO < %s"
            params.append(hoje)
        elif situacao == "paga":
            sql += " AND k.STATUS = 1"
        elif situacao == "cancelada":
            sql += " AND k.STATUS = 2"
        else:
            sql += " AND k.STATUS <> 2"
        if id_emitente:
            # Débitos não têm emitente: o filtro vale só para os créditos.
            sql += " AND (k.TIPO = 'P' OR k.ID_EMITENTE = %s)"
            params.append(id_emitente)
        if id_grupo:
            sql += " AND k.ID_GRUPO = %s"
            params.append(id_grupo)
        sql += f" ORDER BY {coluna}, k.TIPO, k.ID_CONTA LIMIT {_LIMITE + 1}"
        return db.query_all(sql, tuple(params), map_cls=SimpleNamespace)
