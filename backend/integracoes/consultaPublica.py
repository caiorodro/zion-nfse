"""Consultas a serviços públicos para autopreencher cadastros.

- CEP  -> ViaCEP (traz o código IBGE do município, exigido na NFS-e).
- CNPJ -> BrasilAPI (dados públicos da Receita: razão social, endereço, e-mail).

Ambas devolvem None quando o serviço não encontra o dado ou está fora do ar —
quem chama decide o que fazer (ex.: usar o endereço padrão).
"""

from typing import Optional

import requests

from base.documento import so_digitos

_TIMEOUT = 12
_UA = {"User-Agent": "ZionNFSe/1.0"}


def consultar_cep(cep: str) -> Optional[dict]:
    cep = so_digitos(cep)
    if len(cep) != 8:
        return None
    try:
        r = requests.get(f"https://viacep.com.br/ws/{cep}/json/", timeout=_TIMEOUT, headers=_UA)
        if not r.ok:
            return None
        d = r.json()
    except (requests.RequestException, ValueError):
        return None
    if d.get("erro"):
        return None
    return {
        "CEP": cep,
        "ENDERECO": (d.get("logradouro") or "").upper(),
        "COMPLEMENTO": (d.get("complemento") or "").upper(),
        "BAIRRO": (d.get("bairro") or "").upper(),
        "MUNICIPIO": (d.get("localidade") or "").upper(),
        "COD_MUNICIPIO": d.get("ibge") or "",
        "UF": (d.get("uf") or "").upper(),
    }


def _telefone(d: dict) -> str:
    bruto = so_digitos(d.get("ddd_telefone_1") or "")
    return bruto or ""


def consultar_cnpj(cnpj: str) -> Optional[dict]:
    cnpj = so_digitos(cnpj)
    if len(cnpj) != 14:
        return None
    try:
        r = requests.get(
            f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}", timeout=_TIMEOUT, headers=_UA
        )
        if not r.ok:
            return None
        d = r.json()
    except (requests.RequestException, ValueError):
        return None

    logradouro = " ".join(
        p for p in ((d.get("descricao_tipo_de_logradouro") or ""), (d.get("logradouro") or "")) if p
    ).strip()
    cod_ibge = d.get("codigo_municipio_ibge")
    return {
        "CNPJ": cnpj,
        "RAZAO_SOCIAL": (d.get("razao_social") or "").upper(),
        "NOME_FANTASIA": (d.get("nome_fantasia") or "").upper(),
        "ENDERECO": logradouro.upper(),
        "NUMERO_ENDERECO": (d.get("numero") or "").upper(),
        "COMPLEMENTO": (d.get("complemento") or "").upper()[:60],
        "BAIRRO": (d.get("bairro") or "").upper(),
        "CEP": so_digitos(d.get("cep") or ""),
        "MUNICIPIO": (d.get("municipio") or "").upper(),
        "COD_MUNICIPIO": str(cod_ibge) if cod_ibge else "",
        "UF": (d.get("uf") or "").upper(),
        "EMAIL": (d.get("email") or "").lower(),
        "TELEFONE": _telefone(d),
    }
