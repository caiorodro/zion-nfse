"""Consultas do painel financeiro (tela inicial)."""

from typing import List

from infra import db

# Valor efetivo de uma conta quitada (o pago, se houver)
_VALOR = "COALESCE(k.VALOR_PAGO, k.VALOR)"


class DashboardRepository:
    def totais_quitados(self, inicio, fim) -> dict:
        """Receitas (R) e despesas (P) quitadas no período, regime de caixa."""
        linhas = db.query_all(
            f"SELECT k.TIPO, SUM({_VALOR}) AS TOTAL, COUNT(*) AS N FROM tb_conta k "
            "WHERE k.STATUS = 1 AND k.DATA_PAGAMENTO BETWEEN %s AND %s GROUP BY k.TIPO",
            (inicio, fim),
        )
        return {l["TIPO"]: l for l in linhas}

    def por_grupo(self, inicio, fim) -> List[dict]:
        return db.query_all(
            f"SELECT k.TIPO, k.ID_GRUPO, COALESCE(g.NOME, 'Sem grupo') AS GRUPO, "
            f"SUM({_VALOR}) AS TOTAL, COUNT(*) AS N "
            "FROM tb_conta k LEFT JOIN tb_grupo_conta g ON g.ID_GRUPO = k.ID_GRUPO "
            "WHERE k.STATUS = 1 AND k.DATA_PAGAMENTO BETWEEN %s AND %s "
            "GROUP BY k.TIPO, k.ID_GRUPO, g.NOME ORDER BY TOTAL DESC",
            (inicio, fim),
        )

    def evolucao(self, inicio, fim) -> List[dict]:
        return db.query_all(
            # YEAR/MONTH (e não DATE_FORMAT): o mysql.connector não converte
            # "%%" em "%" quando há parâmetros.
            f"SELECT YEAR(k.DATA_PAGAMENTO) AS ANO, MONTH(k.DATA_PAGAMENTO) AS MES, k.TIPO, "
            f"SUM({_VALOR}) AS TOTAL "
            "FROM tb_conta k WHERE k.STATUS = 1 AND k.DATA_PAGAMENTO BETWEEN %s AND %s "
            "GROUP BY ANO, MES, k.TIPO",
            (inicio, fim),
        )

    def faturamento_clientes(self, inicio, fim) -> List[dict]:
        """NFS-e autorizadas por cliente (competência no período)."""
        return db.query_all(
            "SELECT n.ID_CLIENTE, c.RAZAO_SOCIAL, SUM(n.VALOR_SERVICO) AS TOTAL, COUNT(*) AS N "
            "FROM tb_nfse n LEFT JOIN tb_cliente c ON c.ID_CLIENTE = n.ID_CLIENTE "
            "WHERE n.STATUS = 1 AND n.DATA_COMPETENCIA BETWEEN %s AND %s "
            "GROUP BY n.ID_CLIENTE, c.RAZAO_SOCIAL ORDER BY TOTAL DESC",
            (inicio, fim),
        )

    def notas_emitidas(self, inicio, fim) -> List[dict]:
        """NFS-e autorizadas (1) e canceladas (3) por emitente, competência no período."""
        return db.query_all(
            "SELECT n.ID_EMITENTE, COALESCE(e.NOME_FANTASIA, e.RAZAO_SOCIAL) AS EMITENTE, n.STATUS, "
            "SUM(n.VALOR_SERVICO) AS TOTAL, COUNT(*) AS N "
            "FROM tb_nfse n LEFT JOIN tb_emitente e ON e.ID_EMITENTE = n.ID_EMITENTE "
            "WHERE n.STATUS IN (1, 3) AND n.DATA_COMPETENCIA BETWEEN %s AND %s "
            "GROUP BY n.ID_EMITENTE, EMITENTE, n.STATUS ORDER BY TOTAL DESC",
            (inicio, fim),
        )

    def a_faturar(self, inicio, fim) -> dict:
        """Recebimentos do período sem NFS-e autorizada (e não ignorados)."""
        return db.query_one(
            "SELECT COUNT(*) AS N, COALESCE(SUM(r.VALOR), 0) AS TOTAL FROM tb_recebimento r "
            "LEFT JOIN tb_nfse n ON n.ID_NFSE = r.ID_NFSE "
            "WHERE r.IGNORADO = 0 AND (r.ID_NFSE IS NULL OR n.STATUS IN (0, 2)) "
            "AND r.DATA_RECEBIMENTO BETWEEN %s AND %s",
            (f"{inicio} 00:00:00", f"{fim} 23:59:59"),
        )

    def abertas(self, tipo: str, ate=None, de=None) -> dict:
        """Contas em aberto do tipo, com vencimento no intervalo [de, ate]."""
        sql = ("SELECT COUNT(*) AS N, COALESCE(SUM(k.VALOR), 0) AS TOTAL FROM tb_conta k "
               "WHERE k.STATUS = 0 AND k.TIPO = %s")
        params: list = [tipo]
        if de is not None:
            sql += " AND k.DATA_VENCIMENTO >= %s"
            params.append(de)
        if ate is not None:
            sql += " AND k.DATA_VENCIMENTO <= %s"
            params.append(ate)
        return db.query_one(sql, tuple(params))

    def pagantes(self, inicio, fim) -> List[dict]:
        """Clientes com contas a receber quitadas no período."""
        return db.query_all(
            f"SELECT k.ID_CLIENTE, c.RAZAO_SOCIAL, SUM({_VALOR}) AS TOTAL FROM tb_conta k "
            "JOIN tb_cliente c ON c.ID_CLIENTE = k.ID_CLIENTE "
            "WHERE k.TIPO = 'R' AND k.STATUS = 1 AND k.DATA_PAGAMENTO BETWEEN %s AND %s "
            "GROUP BY k.ID_CLIENTE, c.RAZAO_SOCIAL",
            (inicio, fim),
        )
