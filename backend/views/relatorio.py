"""Relatórios financeiros sobre as contas a receber e a pagar.

- DRE (regime de caixa): contas QUITADAS com pagamento no período, crédito
  como receita e débito como despesa, agrupadas por grupo > subgrupo, com os
  títulos de cada linha. Valor = valor pago (ou o da conta, se não houver).
- Contas por período: lista de créditos e/ou débitos pela data escolhida
  (vencimento, pagamento ou lançamento), com totais.
"""

import csv
import io
from datetime import date

from fastapi import HTTPException, status

from base.qBase import qBase
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.relatorioRepository import _LIMITE, BASES, RelatorioRepository
from integracoes import relatorioPdf
from models.conta import ABERTA, PAGA, PAGAR, RECEBER
from views.conta import ContaView

_TIPOS = {"R", "P", "A"}
_SITUACOES = {"", "aberta", "vencida", "paga", "cancelada"}
_SEM_GRUPO = "SEM GRUPO"
_SEM_SUBGRUPO = "Sem subgrupo"


def _erro(msg: str):
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


def _periodo(inicio: str, fim: str) -> tuple:
    try:
        d_ini, d_fim = date.fromisoformat(inicio), date.fromisoformat(fim)
    except (TypeError, ValueError):
        _erro("Período inválido (use AAAA-MM-DD).")
    if d_fim < d_ini:
        _erro("A data final é anterior à inicial.")
    return d_ini, d_fim


def _perc(valor: float, base: float):
    return round(valor * 100 / base, 2) if base else None


class RelatorioView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = RelatorioRepository()
        self._contas = ContaView()

    def _empresa(self) -> str:
        e = EmitenteRepository().buscar_padrao()
        return (e.NOME_FANTASIA or e.RAZAO_SOCIAL) if e else ""

    # ------------------------------------------------------------------ DRE
    def _secao(self, itens: list, base_perc: float) -> dict:
        """Agrupa os títulos em grupo > subgrupo, maiores valores primeiro."""
        grupos: dict = {}
        for i in itens:
            valor = i["VALOR_PAGO"] if i["VALOR_PAGO"] is not None else i["VALOR"]
            g = grupos.setdefault(i["ID_GRUPO"] or 0, {
                "ID_GRUPO": i["ID_GRUPO"], "GRUPO": i["GRUPO"] or _SEM_GRUPO, "subs": {},
            })
            s = g["subs"].setdefault(i["ID_SUBGRUPO"] or 0, {
                "ID_SUBGRUPO": i["ID_SUBGRUPO"], "SUBGRUPO": i["SUBGRUPO"] or _SEM_SUBGRUPO,
                "titulos": [],
            })
            s["titulos"].append({
                "ID_CONTA": i["ID_CONTA"],
                "DATA_PAGAMENTO": i["DATA_PAGAMENTO"],
                "DATA_VENCIMENTO": i["DATA_VENCIMENTO"],
                "PESSOA": i["PESSOA"],
                "DESCRICAO": i["DESCRICAO"],
                "NUMERO_NFSE": i["NUMERO_NFSE"],
                "ORIGEM": i["ORIGEM"],
                "VALOR": round(valor, 2),
            })

        saida = []
        for g in grupos.values():
            subs = []
            for s in g["subs"].values():
                total = round(sum(t["VALOR"] for t in s["titulos"]), 2)
                subs.append({"ID_SUBGRUPO": s["ID_SUBGRUPO"], "SUBGRUPO": s["SUBGRUPO"],
                             "total": total, "perc": _perc(total, base_perc),
                             "quantidade": len(s["titulos"]), "titulos": s["titulos"]})
            subs.sort(key=lambda x: (-x["total"], x["SUBGRUPO"]))
            total = round(sum(s["total"] for s in subs), 2)
            saida.append({"ID_GRUPO": g["ID_GRUPO"], "GRUPO": g["GRUPO"], "total": total,
                          "perc": _perc(total, base_perc),
                          "quantidade": sum(s["quantidade"] for s in subs),
                          # Grupo sem nenhum subgrupo: a tela lista os títulos direto no grupo.
                          "tem_subgrupos": any(s["ID_SUBGRUPO"] for s in subs),
                          "subgrupos": subs})
        saida.sort(key=lambda x: (-x["total"], x["GRUPO"]))
        total = round(sum(g["total"] for g in saida), 2)
        return {"total": total, "perc": _perc(total, base_perc),
                "quantidade": sum(g["quantidade"] for g in saida), "grupos": saida}

    def dre(self, inicio: str, fim: str) -> dict:
        d_ini, d_fim = _periodo(inicio, fim)
        itens = [self._contas._para_dict(k) for k in self._repo.quitadas(d_ini, d_fim)]

        def valor(i):
            return i["VALOR_PAGO"] if i["VALOR_PAGO"] is not None else i["VALOR"]

        receita = round(sum(valor(i) for i in itens if i["TIPO"] == RECEBER), 2)
        receitas = self._secao([i for i in itens if i["TIPO"] == RECEBER], receita)
        despesas = self._secao([i for i in itens if i["TIPO"] == PAGAR], receita)
        resultado = round(receitas["total"] - despesas["total"], 2)
        return {
            "inicio": d_ini.isoformat(),
            "fim": d_fim.isoformat(),
            "receitas": receitas,
            "despesas": despesas,
            "resultado": resultado,
            "margem": _perc(resultado, receita),
        }

    def dre_pdf(self, inicio: str, fim: str, detalhar: bool) -> bytes:
        return relatorioPdf.dre(self.dre(inicio, fim), detalhar, self._empresa())

    # ---------------------------------------------------- contas por período
    def contas(self, tipo: str, base: str, inicio: str, fim: str, situacao: str = "",
               id_emitente: int = 0, id_grupo: int = 0) -> dict:
        if tipo not in _TIPOS:
            _erro("Tipo inválido (R crédito, P débito ou A ambos).")
        if base not in BASES:
            _erro("Data base inválida (vencimento, pagamento ou lançamento).")
        if situacao not in _SITUACOES:
            _erro("Situação inválida.")
        d_ini, d_fim = _periodo(inicio, fim)
        rows = self._repo.contas(tipo, base, d_ini, d_fim, situacao, date.today(),
                                 id_emitente or None, id_grupo or None)
        cortado = len(rows) > _LIMITE
        itens = [self._contas._para_dict(k) for k in rows[:_LIMITE]]

        def totais(lista):
            abertas = [i for i in lista if i["STATUS"] == ABERTA]
            return {
                "quantidade": len(lista),
                "valor": round(sum(i["VALOR"] for i in lista), 2),
                "pago": round(sum(i["VALOR_PAGO"] if i["VALOR_PAGO"] is not None else i["VALOR"]
                                  for i in lista if i["STATUS"] == PAGA), 2),
                "aberto": round(sum(i["VALOR"] for i in abertas), 2),
                "vencido": round(sum(i["VALOR"] for i in abertas if i["VENCIDA"]), 2),
            }

        return {
            "tipo": tipo, "base": base,
            "inicio": d_ini.isoformat(), "fim": d_fim.isoformat(), "situacao": situacao,
            "itens": itens,
            "cortado": cortado,
            "limite": _LIMITE,
            "totais": {
                "R": totais([i for i in itens if i["TIPO"] == RECEBER]),
                "P": totais([i for i in itens if i["TIPO"] == PAGAR]),
            },
        }

    def contas_pdf(self, *args, filtros: str = "") -> bytes:
        return relatorioPdf.contas(self.contas(*args), filtros, self._empresa())

    def contas_csv(self, *args) -> bytes:
        """CSV no formato do Excel brasileiro (; e vírgula decimal, UTF-8 com BOM)."""
        dados = self.contas(*args)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        w.writerow(["Tipo", "Lançamento", "Vencimento", "Pagamento", "Cliente/Fornecedor",
                    "CNPJ/CPF", "Descrição", "Grupo", "Subgrupo", "Emitente", "NFS-e",
                    "Valor", "Valor pago", "Situação", "Origem"])

        def br(v):
            return "" if v is None else f"{v:.2f}".replace(".", ",")

        def dt(v):
            return date.fromisoformat(v).strftime("%d/%m/%Y") if v else ""

        for i in dados["itens"]:
            w.writerow([
                "Crédito" if i["TIPO"] == RECEBER else "Débito",
                dt(i["DATA_LANCAMENTO"]), dt(i["DATA_VENCIMENTO"]), dt(i["DATA_PAGAMENTO"]),
                i["PESSOA"] or "", i["DOC_PESSOA"] or "", i["DESCRICAO"] or "",
                i["GRUPO"] or "", i["SUBGRUPO"] or "", i["EMITENTE"] or "",
                i["NUMERO_NFSE"] or "", br(i["VALOR"]), br(i["VALOR_PAGO"]),
                i["STATUS_TEXTO"], i["ORIGEM"] or "",
            ])
        return ("﻿" + buf.getvalue()).encode("utf-8")
