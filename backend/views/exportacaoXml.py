"""Exportação dos XMLs de saída (NFS-e emitidas) de um período num ZIP.

Conteúdo do ZIP:
    autorizadas/NFSe_<numero>_<chave>.xml
    canceladas/NFSe_<numero>_<chave>.xml      (se pedido)
    resumo.csv                                (uma linha por nota, ; e vírgula decimal)
Com mais de um emitente no período, cada um ganha a sua pasta
(<CNPJ>_<NOME>/autorizadas/...). Usado pela tela e pela API aberta.
"""

import csv
import io
import re
import unicodedata
import zipfile
from datetime import date

from fastapi import HTTPException, status

from base.qBase import qBase
from infra.repositories.nfseRepository import NfseRepository

BASES = {"competencia": "Competência", "emissao": "Emissão"}
_MAX_DIAS = 366


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def _data(texto: str, campo: str) -> date:
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        _erro(f"Data {campo} inválida (use AAAA-MM-DD).")


def _pasta(texto: str) -> str:
    """Nome seguro para pasta/arquivo (sem acento nem símbolo)."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", t).strip("_")[:40] or "EMITENTE"


def _br(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


class ExportacaoXmlView:
    def __init__(self):
        self.qBase = qBase()
        self._repo = NfseRepository()

    def _parametros(self, inicio, fim, base, ambiente):
        d_ini, d_fim = _data(inicio, "inicial"), _data(fim, "final")
        if d_fim < d_ini:
            _erro("A data final é anterior à inicial.")
        if (d_fim - d_ini).days > _MAX_DIAS:
            _erro("Período máximo de 1 ano por exportação.")
        if base not in BASES:
            _erro("Base inválida (competencia ou emissao).")
        if ambiente not in (1, 2):
            _erro("Ambiente inválido (1 produção, 2 produção restrita).")
        return d_ini, d_fim

    def resumo(self, inicio: str, fim: str, base: str = "competencia", id_emitente: int = 0,
               incluir_canceladas: bool = True, ambiente: int = 1) -> dict:
        """Prévia do que vai no ZIP (sem o conteúdo dos XMLs)."""
        d_ini, d_fim = self._parametros(inicio, fim, base, ambiente)
        rows = self._repo.para_exportacao(base, d_ini, d_fim, ambiente, id_emitente or None,
                                          incluir_canceladas)
        itens = [{
            "ID_NFSE": r.ID_NFSE, "NUMERO_NFSE": r.NUMERO_NFSE, "CHAVE_ACESSO": r.CHAVE_ACESSO,
            "STATUS": r.STATUS, "SITUACAO": "Autorizada" if r.STATUS == 1 else "Cancelada",
            "DATA_COMPETENCIA": r.DATA_COMPETENCIA.isoformat(),
            "DATA_EMISSAO": r.DATA_EMISSAO.strftime("%d/%m/%Y %H:%M") if r.DATA_EMISSAO else None,
            "TOMADOR": r.RAZAO_SOCIAL, "TOMADOR_DOC": r.CNPJ, "EMITENTE": r.EMITENTE,
            "VALOR_SERVICO": self.qBase.toFloat(r.VALOR_SERVICO), "TEM_XML": bool(r.TEM_XML),
        } for r in rows]
        aut = [i for i in itens if i["STATUS"] == 1]
        return {
            "itens": itens,
            "autorizadas": len(aut),
            "valor_autorizado": round(sum(i["VALOR_SERVICO"] for i in aut), 2),
            "canceladas": sum(1 for i in itens if i["STATUS"] == 3),
            "sem_xml": sum(1 for i in itens if not i["TEM_XML"]),
            "arquivos": sum(1 for i in itens if i["TEM_XML"]),
            "emitentes": len({i["EMITENTE"] for i in itens}),
        }

    def gerar_zip(self, inicio: str, fim: str, base: str = "competencia", id_emitente: int = 0,
                  incluir_canceladas: bool = True, ambiente: int = 1) -> tuple:
        """(bytes do ZIP, nome do arquivo)."""
        d_ini, d_fim = self._parametros(inicio, fim, base, ambiente)
        rows = [r for r in self._repo.para_exportacao(base, d_ini, d_fim, ambiente, id_emitente or None,
                                                      incluir_canceladas, com_xml=True) if r.TEM_XML]
        if not rows:
            _erro("Nenhuma NFS-e com XML no período e filtros escolhidos.", status.HTTP_404_NOT_FOUND)

        varios = len({r.ID_EMITENTE for r in rows}) > 1
        csv_buf = io.StringIO()
        w = csv.writer(csv_buf, delimiter=";", lineterminator="\r\n")
        w.writerow(["Emitente", "CNPJ emitente", "Número NFS-e", "Chave de acesso", "Competência",
                    "Emissão", "Tomador", "CNPJ/CPF tomador", "Valor do serviço", "ISS", "Situação", "Arquivo"])

        mem = io.BytesIO()
        with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as z:
            for r in rows:
                pasta = f"{r.EMITENTE_CNPJ}_{_pasta(r.EMITENTE)}/" if varios else ""
                pasta += "autorizadas/" if r.STATUS == 1 else "canceladas/"
                nome = f"{pasta}NFSe_{r.NUMERO_NFSE or r.ID_NFSE}_{r.CHAVE_ACESSO or r.ID_NFSE}.xml"
                z.writestr(nome, r.XML_NFSE.encode("utf-8"))
                w.writerow([
                    r.EMITENTE, r.EMITENTE_CNPJ, r.NUMERO_NFSE, r.CHAVE_ACESSO,
                    r.DATA_COMPETENCIA.strftime("%d/%m/%Y"),
                    r.DATA_EMISSAO.strftime("%d/%m/%Y %H:%M") if r.DATA_EMISSAO else "",
                    r.RAZAO_SOCIAL, r.CNPJ or "",
                    _br(self.qBase.toFloat(r.VALOR_SERVICO)), _br(self.qBase.toFloat(r.VALOR_ISS)),
                    "Autorizada" if r.STATUS == 1 else "Cancelada", nome,
                ])
            # BOM: o Excel abre o CSV com acentos certos
            z.writestr("resumo.csv", ("﻿" + csv_buf.getvalue()).encode("utf-8"))
        sufixo = "" if ambiente == 1 else "_homologacao"
        return mem.getvalue(), f"xmls_nfse_{d_ini:%Y%m%d}_{d_fim:%Y%m%d}{sufixo}.zip"
