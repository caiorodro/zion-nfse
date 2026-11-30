"""Painel financeiro da tela inicial: resumo do mês (regime de caixa, como a
DRE), receitas x despesas por grupo, evolução de 6 meses, faturamento por
cliente (NFS-e autorizadas) e pontos de atenção."""

import calendar
from datetime import date, timedelta

from fastapi import HTTPException, status

from base.qBase import qBase
from infra.repositories.dashboardRepository import DashboardRepository

_MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
_TOP_CLIENTES = 10
_TOP_SEM_PAGAMENTO = 8


def _mes(ano: int, mes: int, desloc: int = 0):
    """(primeiro dia, último dia) do mês deslocado `desloc` meses."""
    i = ano * 12 + (mes - 1) + desloc
    a, m = divmod(i, 12)
    m += 1
    return date(a, m, 1), date(a, m, calendar.monthrange(a, m)[1])


def _perc(parte: float, total: float):
    return round(parte * 100 / total, 1) if total else None


def _variacao(atual: float, anterior: float):
    return round((atual - anterior) * 100 / anterior, 1) if anterior else None


class DashboardView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = DashboardRepository()

    def _f(self, v) -> float:
        return round(self.qBase.toFloat(v), 2)

    def resumo(self, mes: str = "") -> dict:
        hoje = date.today()
        try:
            ano, m = (int(x) for x in mes.split("-")) if mes else (hoje.year, hoje.month)
            ini, fim = _mes(ano, m)
        except (TypeError, ValueError):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mês inválido (use AAAA-MM).")
        ini_ant, fim_ant = _mes(ano, m, -1)
        mes_corrente = ini <= hoje <= fim

        # ---- indicadores
        tot, tot_ant = self._repo.totais_quitados(ini, fim), self._repo.totais_quitados(ini_ant, fim_ant)
        rec = self._f((tot.get("R") or {}).get("TOTAL"))
        desp = self._f((tot.get("P") or {}).get("TOTAL"))
        rec_ant = self._f((tot_ant.get("R") or {}).get("TOTAL"))
        desp_ant = self._f((tot_ant.get("P") or {}).get("TOTAL"))
        # Ainda a entrar/sair no mês (em aberto, vencendo até o fim do mês;
        # no mês corrente inclui as vencidas, que ainda podem ser pagas)
        de = None if mes_corrente else ini
        rec_aberto = self._repo.abertas("R", ate=fim, de=de)
        desp_aberto = self._repo.abertas("P", ate=fim, de=de)
        projetado = round(rec - desp + self._f(rec_aberto["TOTAL"]) - self._f(desp_aberto["TOTAL"]), 2)

        indicadores = {
            "receitas": rec, "receitas_qtd": int((tot.get("R") or {}).get("N") or 0),
            "receitas_ant": rec_ant, "receitas_var": _variacao(rec, rec_ant),
            "despesas": desp, "despesas_qtd": int((tot.get("P") or {}).get("N") or 0),
            "despesas_ant": desp_ant, "despesas_var": _variacao(desp, desp_ant),
            "resultado": round(rec - desp, 2), "resultado_ant": round(rec_ant - desp_ant, 2),
            "margem": _perc(rec - desp, rec),
            "a_receber": self._f(rec_aberto["TOTAL"]), "a_pagar": self._f(desp_aberto["TOTAL"]),
            "projetado": projetado,
        }

        # ---- notas fiscais emitidas (NFS-e por competência)
        def _notas(ini_p, fim_p):
            aut, canc, por_emit = 0.0, 0, {}
            qtd = 0
            for r in self._repo.notas_emitidas(ini_p, fim_p):
                if int(r["STATUS"]) == 3:
                    canc += int(r["N"])
                    continue
                v = self._f(r["TOTAL"])
                aut += v
                qtd += int(r["N"])
                por_emit[r["ID_EMITENTE"]] = {"EMITENTE": r["EMITENTE"] or "—", "total": v,
                                              "quantidade": int(r["N"])}
            return round(aut, 2), qtd, canc, sorted(por_emit.values(), key=lambda e: -e["total"])

        nf_total, nf_qtd, nf_canc, nf_emit = _notas(ini, fim)
        nf_total_ant, nf_qtd_ant, _, _ = _notas(ini_ant, fim_ant)
        indicadores.update({
            "notas_total": nf_total, "notas_qtd": nf_qtd, "notas_canceladas": nf_canc,
            "notas_total_ant": nf_total_ant, "notas_qtd_ant": nf_qtd_ant,
            "notas_var": _variacao(nf_total, nf_total_ant),
            "notas_emitentes": nf_emit,
        })

        # ---- por grupo
        grupos = {"R": [], "P": []}
        for g in self._repo.por_grupo(ini, fim):
            total = self._f(g["TOTAL"])
            grupos[g["TIPO"]].append({
                "ID_GRUPO": g["ID_GRUPO"], "GRUPO": g["GRUPO"], "total": total,
                "quantidade": int(g["N"]),
                "perc": _perc(total, rec if g["TIPO"] == "R" else desp),
            })

        # ---- evolução (6 meses até o escolhido)
        ini_evo = _mes(ano, m, -5)[0]
        brutos = {(f'{int(e["ANO"]):04d}-{int(e["MES"]):02d}', e["TIPO"]): self._f(e["TOTAL"])
                  for e in self._repo.evolucao(ini_evo, fim)}
        evolucao = []
        for d in range(-5, 1):
            p = _mes(ano, m, d)[0]
            chave = p.strftime("%Y-%m")
            r, dp = brutos.get((chave, "R"), 0.0), brutos.get((chave, "P"), 0.0)
            evolucao.append({"mes": chave, "rotulo": f"{_MESES[p.month - 1]}/{p.year % 100:02d}",
                             "receitas": r, "despesas": dp, "resultado": round(r - dp, 2)})

        # ---- faturamento por cliente (NFS-e autorizadas)
        fat = self._repo.faturamento_clientes(ini, fim)
        fat_total = round(sum(self._f(c["TOTAL"]) for c in fat), 2)
        itens = [{"ID_CLIENTE": c["ID_CLIENTE"], "CLIENTE": c["RAZAO_SOCIAL"] or "—",
                  "total": self._f(c["TOTAL"]), "quantidade": int(c["N"]),
                  "perc": _perc(self._f(c["TOTAL"]), fat_total)} for c in fat]
        top, resto = itens[:_TOP_CLIENTES], itens[_TOP_CLIENTES:]
        clientes = {
            "total": fat_total, "notas": sum(c["quantidade"] for c in itens),
            "clientes": len(itens), "itens": top,
            "outros": {"clientes": len(resto), "total": round(sum(c["total"] for c in resto), 2),
                       "perc": _perc(sum(c["total"] for c in resto), fat_total)} if resto else None,
            "ticket_medio": round(fat_total / len(itens), 2) if itens else 0,
            "concentracao_top3": _perc(sum(c["total"] for c in itens[:3]), fat_total),
        }

        # ---- atenção
        a_fat = self._repo.a_faturar(ini, fim)
        r_venc = self._repo.abertas("R", ate=hoje - timedelta(days=1))
        p_venc = self._repo.abertas("P", ate=hoje - timedelta(days=1))
        p_7 = self._repo.abertas("P", de=hoje, ate=hoje + timedelta(days=7))
        r_7 = self._repo.abertas("R", de=hoje, ate=hoje + timedelta(days=7))
        pagaram_agora = {c["ID_CLIENTE"] for c in self._repo.pagantes(ini, fim)}
        sem_pagamento = sorted(
            ({"ID_CLIENTE": c["ID_CLIENTE"], "CLIENTE": c["RAZAO_SOCIAL"],
              "valor_anterior": self._f(c["TOTAL"])}
             for c in self._repo.pagantes(ini_ant, fim_ant) if c["ID_CLIENTE"] not in pagaram_agora),
            key=lambda c: -c["valor_anterior"],
        )

        def qv(row):
            return {"quantidade": int(row["N"] or 0), "valor": self._f(row["TOTAL"])}

        atencao = {
            "a_faturar": qv(a_fat),
            "receber_vencido": qv(r_venc),
            "receber_7dias": qv(r_7),
            "pagar_vencido": qv(p_venc),
            "pagar_7dias": qv(p_7),
            "sem_pagamento": {
                "quantidade": len(sem_pagamento),
                "valor": round(sum(c["valor_anterior"] for c in sem_pagamento), 2),
                "itens": sem_pagamento[:_TOP_SEM_PAGAMENTO],
            },
        }

        return {
            "mes": ini.strftime("%Y-%m"),
            "rotulo": f"{_MESES[ini.month - 1]}/{ini.year}",
            "rotulo_anterior": f"{_MESES[ini_ant.month - 1]}/{ini_ant.year}",
            "inicio": ini.isoformat(), "fim": fim.isoformat(),
            "mes_corrente": mes_corrente,
            "indicadores": indicadores, "grupos": grupos, "evolucao": evolucao,
            "clientes": clientes, "atencao": atencao,
        }
