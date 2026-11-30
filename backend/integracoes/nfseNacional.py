"""Emissão de NFS-e pela API do Sistema Nacional (Sefin Nacional).

Fluxo de emissão:
  1. monta a DPS (leiaute 1.01 — XSDs oficiais em schemas/nfse_1.01);
  2. assina infDPS (XMLDSig enveloped, RSA-SHA256, cert A1 do emitente);
  3. valida contra o XSD antes de enviar;
  4. POST {sefin}/nfse  com {"dpsXmlGZipB64": base64(gzip(xml))}, via mTLS;
  5. 201 -> chaveAcesso + nfseXmlGZipB64 (XML autorizado) ; 4xx -> erros[].

Recuperação: se uma transmissão anterior caiu por timeout, o ID da DPS fica
gravado; antes de reenviar consultamos GET /dps/{idDps} para não duplicar.

Cancelamento: evento e101101 em POST {sefin}/nfse/{chave}/eventos.

Docs: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica
"""

import base64
import gzip
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from base.documento import so_digitos
from infra.repositories.clienteRepository import ClienteRepository
from infra.repositories.emitenteRepository import EmitenteRepository
from infra.repositories.nfseRepository import NfseRepository
from infra import db
from infra.schema import agora
from integracoes import certificado
from models.nfse import AUTORIZADA, CANCELADA, REJEITADA

NS = "http://www.sped.fazenda.gov.br/nfse"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"
VERSAO = "1.01"
VER_APLIC = "ZionNFSe-1.0"

SEFIN = {
    1: "https://sefin.nfse.gov.br/SefinNacional",
    2: "https://sefin.producaorestrita.nfse.gov.br/SefinNacional",
}

_TIMEOUT = 60
_FUSO_BR = timezone(timedelta(hours=-3))
_SCHEMAS = Path(__file__).resolve().parent.parent / "schemas"

# Leiaute por ambiente. A Produção Restrita recebe as mudanças antes da
# Produção: o pacote de out/2026 exige <finNFSe> em infDPS, campo que o
# schema de produção (fev/2026) nem aceita. Quando a Produção adotar o
# leiaute novo, troque NFSE_LAYOUT_PRODUCAO=novo no .env.
#   atual -> schemas/nfse_1.01            (sem finNFSe)
#   novo  -> schemas/nfse_1.01_prodrest   (finNFSe=0, NFS-e regular)
_LAYOUT = {
    1: os.getenv("NFSE_LAYOUT_PRODUCAO", "atual").strip().lower(),
    2: os.getenv("NFSE_LAYOUT_RESTRITA", "novo").strip().lower(),
}


def _layout_novo(ambiente: int) -> bool:
    return _LAYOUT.get(int(ambiente)) == "novo"


def _xsd_dir(ambiente: int) -> Path:
    return _SCHEMAS / ("nfse_1.01_prodrest" if _layout_novo(ambiente) else "nfse_1.01")
# Verificação do certificado do servidor. A Sefin usa cadeia ICP-Brasil em
# alguns hosts; se o Python não confiar, aponte NFSE_CA_BUNDLE para o .pem da
# cadeia (preferível) ou, só em teste, NFSE_SSL_VERIFY=0.
_VERIFY = os.getenv("NFSE_CA_BUNDLE") or (os.getenv("NFSE_SSL_VERIFY", "1") != "0")


class NfseErro(Exception):
    pass


# ------------------------------------------------------------------ helpers
def _dec(valor) -> str:
    return str(Decimal(str(valor or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _sub(pai, tag: str, texto=None):
    el = etree.SubElement(pai, f"{{{NS}}}{tag}")
    if texto is not None:
        el.text = str(texto)
    return el


def _limpo(texto, tamanho: int) -> str:
    return " ".join(str(texto or "").split())[:tamanho]


_DECLARACAO = b'<?xml version="1.0" encoding="UTF-8"?>'


def _gz_b64(xml: bytes) -> str:
    # A Sefin exige a declaração com encoding UTF-8 (senão: E1229). Ela fica
    # fora do elemento assinado, então não altera a assinatura.
    if not xml.lstrip().startswith(b"<?xml"):
        xml = _DECLARACAO + xml
    return base64.b64encode(gzip.compress(xml)).decode("ascii")


def _de_gz_b64(texto: str) -> str:
    return gzip.decompress(base64.b64decode(texto)).decode("utf-8")


def _texto_xml(xml: str, tag: str) -> str:
    try:
        raiz = etree.fromstring(xml.encode("utf-8"))
    except etree.XMLSyntaxError:
        return ""
    for el in raiz.iter():
        if isinstance(el.tag, str) and etree.QName(el).localname == tag and el.text:
            return el.text.strip()
    return ""


def id_dps(cod_mun: str, cnpj: str, serie: str, numero: int) -> str:
    """DPS + cMun(7) + tpInsc(1: 1=CPF, 2=CNPJ) + inscrição(14) + série(5) + nDPS(15)."""
    doc = so_digitos(cnpj)
    tipo = "2" if len(doc) == 14 else "1"
    return f"DPS{cod_mun}{tipo}{doc.zfill(14)}{str(serie).zfill(5)}{str(numero).zfill(15)}"


# ---------------------------------------------------------------- montagem
def _endereco(pai, c) -> None:
    """Grupo `end` do tomador — só se o endereço nacional estiver completo."""
    cep, cmun = so_digitos(c.CEP), so_digitos(c.COD_MUNICIPIO)
    if not (len(cep) == 8 and len(cmun) == 7 and c.ENDERECO and c.BAIRRO):
        return
    end = _sub(pai, "end")
    nac = _sub(end, "endNac")
    _sub(nac, "cMun", cmun)
    _sub(nac, "CEP", cep)
    _sub(end, "xLgr", _limpo(c.ENDERECO, 255))
    _sub(end, "nro", _limpo(c.NUMERO_ENDERECO or "S/N", 60))
    if c.COMPLEMENTO:
        _sub(end, "xCpl", _limpo(c.COMPLEMENTO, 156))
    _sub(end, "xBairro", _limpo(c.BAIRRO, 60))


def montar_dps(emit, cli, nota, numero: int, ambiente: int, dh_emi: datetime) -> tuple:
    """Devolve (elemento DPS sem assinatura, Id da DPS)."""
    cmun_emit = so_digitos(emit.COD_MUNICIPIO)
    ident = id_dps(cmun_emit, emit.CNPJ, emit.SERIE_DPS, numero)

    dps = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS})
    dps.set("versao", VERSAO)
    inf = _sub(dps, "infDPS")
    inf.set("Id", ident)

    _sub(inf, "tpAmb", ambiente)
    _sub(inf, "dhEmi", dh_emi.strftime("%Y-%m-%dT%H:%M:%S-03:00"))
    _sub(inf, "verAplic", VER_APLIC)
    _sub(inf, "serie", str(int(emit.SERIE_DPS or 1)))
    _sub(inf, "nDPS", numero)
    _sub(inf, "dCompet", nota.DATA_COMPETENCIA.isoformat())
    _sub(inf, "tpEmit", 1)
    if _layout_novo(ambiente):
        _sub(inf, "finNFSe", 0)  # 0 = NFS-e regular
    _sub(inf, "cLocEmi", cmun_emit)

    # Prestador: o Sistema Nacional completa nome/endereço pelo cadastro (CNC).
    prest = _sub(inf, "prest")
    _sub(prest, "CNPJ", emit.CNPJ)
    if so_digitos(emit.INSCRICAO_MUNICIPAL):
        # A Sefin 1.6.0 compara a IM como texto com o CNC, que a guarda com
        # 15 dígitos (o Emissor Web envia "000000027650006"); sem os zeros à
        # esquerda a DPS é rejeitada com E0116.
        _sub(prest, "IM", so_digitos(emit.INSCRICAO_MUNICIPAL).zfill(15))
    if emit.TELEFONE and 6 <= len(so_digitos(emit.TELEFONE)) <= 20:
        _sub(prest, "fone", so_digitos(emit.TELEFONE))
    if emit.EMAIL:
        _sub(prest, "email", emit.EMAIL)
    reg = _sub(prest, "regTrib")
    _sub(reg, "opSimpNac", int(emit.OPCAO_SIMPLES))
    if int(emit.OPCAO_SIMPLES) == 3:
        # 1 = tributos federais e municipal apurados pelo Simples Nacional
        _sub(reg, "regApTribSN", 1)
    _sub(reg, "regEspTrib", int(emit.REGIME_ESPECIAL or 0))

    # Tomador
    doc = so_digitos(cli.CNPJ)
    toma = _sub(inf, "toma")
    if len(doc) == 14:
        _sub(toma, "CNPJ", doc)
    elif len(doc) == 11:
        _sub(toma, "CPF", doc)
    else:
        _sub(toma, "cNaoNIF", 2)  # 2 = dispensado do NIF
    _sub(toma, "xNome", _limpo(cli.RAZAO_SOCIAL, 300))
    _endereco(toma, cli)
    if cli.TELEFONE and 6 <= len(so_digitos(cli.TELEFONE)) <= 20:
        _sub(toma, "fone", so_digitos(cli.TELEFONE))
    if cli.EMAIL:
        _sub(toma, "email", cli.EMAIL)

    # Serviço
    serv = _sub(inf, "serv")
    loc = _sub(serv, "locPrest")
    _sub(loc, "cLocPrestacao", cmun_emit)
    cserv = _sub(serv, "cServ")
    _sub(cserv, "cTribNac", nota.COD_TRIB_NACIONAL)
    if nota.COD_TRIB_MUNICIPAL:
        _sub(cserv, "cTribMun", nota.COD_TRIB_MUNICIPAL)
    # No leiaute novo o cNBS vem antes da descrição; no atual, depois.
    if nota.COD_NBS and _layout_novo(ambiente):
        _sub(cserv, "cNBS", nota.COD_NBS)
    _sub(cserv, "xDescServ", _limpo(nota.DESCRICAO_SERVICO, 2000))
    if nota.COD_NBS and not _layout_novo(ambiente):
        _sub(cserv, "cNBS", nota.COD_NBS)

    # Valores
    valores = _sub(inf, "valores")
    vsp = _sub(valores, "vServPrest")
    _sub(vsp, "vServ", _dec(nota.VALOR_SERVICO))
    trib = _sub(valores, "trib")
    tmun = _sub(trib, "tribMun")
    _sub(tmun, "tribISSQN", 1)       # 1 = operação tributável
    _sub(tmun, "tpRetISSQN", 1)      # 1 = não retido
    # A alíquota só é informada por optante do Simples (ME/EPP); para os
    # demais o Sistema Nacional aplica a alíquota parametrizada no município.
    if int(emit.OPCAO_SIMPLES) == 3 and float(nota.ALIQUOTA_ISS or 0) > 0:
        _sub(tmun, "pAliq", _dec(nota.ALIQUOTA_ISS))
    tot = _sub(trib, "totTrib")
    perc_sn = float(getattr(emit, "PERC_TRIB_SN", 0) or 0)
    if int(emit.OPCAO_SIMPLES) in (2, 3) and perc_sn > 0:
        # Optante do Simples: % aproximado total dos tributos (alíquota efetiva do DAS)
        _sub(tot, "pTotTribSN", _dec(perc_sn))
    else:
        _sub(tot, "indTotTrib", 0)   # 0 = não informa tributos aproximados

    return dps, ident


_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
_ENVELOPED = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
_RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
_SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"


def _ds(pai, tag: str, texto=None, **attrs):
    el = etree.SubElement(pai, f"{{{NS_DS}}}{tag}", **attrs)
    if texto is not None:
        el.text = texto
    return el


def assinar(raiz, ref_id: str, c) -> bytes:
    """XMLDSig enveloped (RSA-SHA256, C14N 1.0 inclusivo) do elemento com
    Id=ref_id. A Signature vai como último filho da raiz (irmã de
    infDPS/infPedReg), com namespace default, sem prefixo ds:.

    Implementado à mão (signxml calculava o digest com outra canonicalização).

    Atenção: a C14N *inclusiva* do lxml aplicada a um subelemento é bugada
    neste documento (emite xmlns="" em filhos como <prest><CNPJ>), e a Sefin
    rejeitava com E0714. Como o único namespace em escopo é o default (o da
    NFS-e, e o do xmldsig dentro da Signature) e ele é usado pelos próprios
    elementos, a C14N inclusiva correta é idêntica à exclusiva. Por isso a
    serialização usa exclusive=True, com a trava abaixo garantindo a
    equivalência. Conferido contra libxmlsec1 (python-xmlsec).

    `c` é o certificado do emitente (certificado.carregar(emit)).
    """
    # Reparse: garante árvore "limpa" (namespaces resolvidos como no destino).
    raiz = etree.fromstring(etree.tostring(raiz))
    if dict(raiz.nsmap) != {None: NS}:
        raise NfseErro("Assinatura: namespaces inesperados no XML; a canonicalização "
                       "exclusiva deixaria de equivaler à inclusiva declarada.")
    alvo = next(
        (el for el in raiz.iter() if isinstance(el.tag, str) and el.get("Id") == ref_id), None
    )
    if alvo is None:
        raise NfseErro(f"Elemento com Id {ref_id} não encontrado para assinar.")

    # O alvo não contém a Signature (ela é irmã), então o transform
    # enveloped-signature não remove nada; o digest é o C14N do alvo.
    digest = base64.b64encode(
        hashes_sha256(etree.tostring(alvo, method="c14n", exclusive=True, with_comments=False))
    ).decode()

    sig = etree.SubElement(raiz, f"{{{NS_DS}}}Signature", nsmap={None: NS_DS})
    si = _ds(sig, "SignedInfo")
    _ds(si, "CanonicalizationMethod", Algorithm=_C14N)
    _ds(si, "SignatureMethod", Algorithm=_RSA_SHA256)
    ref = _ds(si, "Reference", URI=f"#{ref_id}")
    tr = _ds(ref, "Transforms")
    _ds(tr, "Transform", Algorithm=_ENVELOPED)
    _ds(tr, "Transform", Algorithm=_C14N)
    _ds(ref, "DigestMethod", Algorithm=_SHA256)
    _ds(ref, "DigestValue", digest)

    # SignedInfo é canonicalizado já posicionado na árvore (contexto de ns final).
    si_c14n = etree.tostring(si, method="c14n", exclusive=True, with_comments=False)
    assinatura = c.chave.sign(si_c14n, padding.PKCS1v15(), hashes.SHA256())
    _ds(sig, "SignatureValue", base64.b64encode(assinatura).decode())
    ki = _ds(sig, "KeyInfo")
    x509 = _ds(ki, "X509Data")
    der = c.cert.public_bytes(serialization.Encoding.DER)
    _ds(x509, "X509Certificate", base64.b64encode(der).decode())

    return etree.tostring(raiz, xml_declaration=False, encoding="utf-8")


def hashes_sha256(dados: bytes) -> bytes:
    import hashlib
    return hashlib.sha256(dados).digest()


_schemas: dict = {}


def validar_xsd(xml: bytes, arquivo_xsd: str, ambiente: int = 1) -> None:
    caminho = _xsd_dir(ambiente) / arquivo_xsd
    if caminho not in _schemas:
        _schemas[caminho] = etree.XMLSchema(etree.parse(str(caminho)))
    schema = _schemas[caminho]
    doc = etree.fromstring(xml)
    if not schema.validate(doc):
        erros = "; ".join(f"{e.path}: {e.message}" for e in list(schema.error_log)[:5])
        raise NfseErro(f"XML fora do leiaute oficial: {erros}")


# ---------------------------------------------------------------- transporte
def _cert_emitente(emit):
    """Certificado do emitente, conferindo que é da mesma empresa."""
    try:
        c = certificado.carregar(emit)
        certificado.confere_cnpj(c, emit.CNPJ)
    except certificado.CertificadoErro as ex:
        raise NfseErro(str(ex))
    if c.vencido:
        raise NfseErro(f"O certificado de {c.titular} venceu em {c.validade:%d/%m/%Y}.")
    return c


def _req(metodo: str, url: str, c, corpo=None) -> requests.Response:
    try:
        with certificado.arquivos_pem(c) as (cert, chave):
            return requests.request(
                metodo, url, json=corpo, cert=(cert, chave), verify=_VERIFY,
                timeout=_TIMEOUT, headers={"Accept": "application/json"},
            )
    except certificado.CertificadoErro as ex:
        raise NfseErro(str(ex))
    except requests.exceptions.SSLError as ex:
        raise NfseErro(f"Falha TLS com a Sefin Nacional (certificado do servidor/cliente): {ex}")
    except requests.RequestException as ex:
        raise ConnectionError(f"Sem resposta da Sefin Nacional ({ex.__class__.__name__}).")


def _erros(resp: requests.Response) -> str:
    try:
        corpo = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}: {resp.text[:500]}"
    itens = []
    for chave in ("erros", "Erros", "erro", "Erro"):
        val = corpo.get(chave) if isinstance(corpo, dict) else None
        if val:
            itens = val if isinstance(val, list) else [val]
            break
    if not itens:
        return f"HTTP {resp.status_code}: {json.dumps(corpo, ensure_ascii=False)[:500]}"
    partes = []
    for e in itens:
        if isinstance(e, dict):
            low = {k.lower(): v for k, v in e.items()}
            partes.append(" - ".join(str(x) for x in (
                low.get("codigo"), low.get("descricao"), low.get("complemento")) if x))
        else:
            partes.append(str(e))
    return " | ".join(partes)


# ----------------------------------------------------------------- operações
def _recuperar(base: str, ident: str, c):
    """Chave de acesso de uma DPS já recebida pela Sefin, ou None."""
    try:
        r = _req("GET", f"{base}/dps/{ident}", c)
    except ConnectionError:
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json().get("chaveAcesso")
    except ValueError:
        return None


def _autorizar(repo, id_nfse: int, chave: str, xml_nfse: str) -> None:
    dh = _texto_xml(xml_nfse, "dhProc")
    try:
        dt = datetime.fromisoformat(dh).astimezone(_FUSO_BR).replace(tzinfo=None) if dh else agora()
    except ValueError:
        dt = agora()
    repo.gravar_campos(id_nfse, {
        "STATUS": AUTORIZADA,
        "CHAVE_ACESSO": chave,
        "NUMERO_NFSE": _texto_xml(xml_nfse, "nNFSe") or None,
        "XML_NFSE": xml_nfse,
        "DATA_EMISSAO": dt,
        "MENSAGEM_RETORNO": None,
    }, agora())


def pendencias_emissao(emit, cli) -> list:
    """O que impediria emitir uma nota deste emitente para este cliente,
    conferido sem falar com a Sefin (usado antes de gerar uma cobrança que
    emite a nota sozinha no pagamento)."""
    faltando = []
    if emit is None:
        return ["selecione o emitente"]
    if not emit.ATIVO:
        faltando.append(f"o emitente {emit.RAZAO_SOCIAL} está inativo")
    if len(so_digitos(emit.COD_MUNICIPIO)) != 7:
        faltando.append("código IBGE do município do emitente")
    if len(so_digitos(emit.COD_TRIB_NACIONAL)) != 6:
        faltando.append("código de tributação nacional do emitente (6 dígitos)")
    try:
        _cert_emitente(emit)
    except NfseErro as ex:
        faltando.append(str(ex).rstrip("."))
    if cli is None:
        faltando.append("selecione o cliente")
    elif len(so_digitos(cli.CNPJ)) not in (11, 14):
        faltando.append(f"CNPJ/CPF do cliente {cli.RAZAO_SOCIAL}")
    return faltando


def emitir(id_nfse: int) -> None:
    repo, emit_repo = NfseRepository(), EmitenteRepository()
    nota = repo.buscar(id_nfse)
    emit = emit_repo.buscar(nota.ID_EMITENTE) if nota.ID_EMITENTE else None
    if emit is None:
        raise NfseErro("Selecione o emitente da nota.")
    if not emit.ATIVO:
        raise NfseErro(f"O emitente {emit.RAZAO_SOCIAL} está inativo.")
    cli = ClienteRepository().buscar(nota.ID_CLIENTE)

    faltando = []
    if len(so_digitos(emit.COD_MUNICIPIO)) != 7:
        faltando.append("código IBGE do município do emitente")
    if not nota.COD_TRIB_NACIONAL or len(nota.COD_TRIB_NACIONAL) != 6:
        faltando.append("código de tributação nacional (6 dígitos)")
    if nota.COD_TRIB_MUNICIPAL and len(nota.COD_TRIB_MUNICIPAL) != 3:
        faltando.append("código de tributação municipal deve ter 3 dígitos")
    if faltando:
        raise NfseErro("Antes de emitir, ajuste: " + "; ".join(faltando) + ".")

    ambiente = int(emit.AMBIENTE_NFSE)
    base = SEFIN[ambiente]
    cert = _cert_emitente(emit)

    # Transmissão anterior sem resposta? Confere se a DPS já virou NFS-e.
    if nota.ID_DPS and nota.NUMERO_DPS:
        chave = _recuperar(base, nota.ID_DPS, cert)
        if chave:
            r = _req("GET", f"{base}/nfse/{chave}", cert)
            if r.ok and r.json().get("nfseXmlGZipB64"):
                _autorizar(repo, id_nfse, chave, _de_gz_b64(r.json()["nfseXmlGZipB64"]))
                return

    # Número da DPS: reaproveita o da tentativa rejeitada (a Sefin não guarda
    # DPS rejeitada); senão reserva o próximo com lock na linha do emitente.
    numero = nota.NUMERO_DPS
    if not numero or int(nota.AMBIENTE) != ambiente:
        with db.transaction() as conn:
            numero = emit_repo.reservar_numero_dps_in(conn, emit.ID_EMITENTE)
            repo.gravar_campos_in(conn, id_nfse, {
                "NUMERO_DPS": numero, "SERIE_DPS": str(emit.SERIE_DPS), "AMBIENTE": ambiente,
            }, agora())

    # dhEmi não pode ficar à frente do relógio da Sefin: recua 1 minuto.
    dh_emi = datetime.now(_FUSO_BR).replace(tzinfo=None) - timedelta(minutes=1)
    dps, ident = montar_dps(emit, cli, nota, int(numero), ambiente, dh_emi)
    xml = assinar(dps, ident, cert)
    validar_xsd(xml, "DPS_v1.01.xsd", ambiente)

    repo.gravar_campos(id_nfse, {"ID_DPS": ident, "XML_DPS": xml.decode("utf-8")}, agora())

    try:
        resp = _req("POST", f"{base}/nfse", cert, {"dpsXmlGZipB64": _gz_b64(xml)})
    except ConnectionError as ex:
        repo.gravar_campos(id_nfse, {
            "MENSAGEM_RETORNO": f"{ex} Clique em Emitir de novo: o sistema confere se a nota "
                                "já foi gerada antes de reenviar.",
        }, agora())
        raise NfseErro(str(ex))

    if resp.status_code in (200, 201):
        corpo = resp.json()
        chave = corpo.get("chaveAcesso")
        xml_nfse = _de_gz_b64(corpo["nfseXmlGZipB64"]) if corpo.get("nfseXmlGZipB64") else ""
        _autorizar(repo, id_nfse, chave, xml_nfse)
        alertas = corpo.get("alertas")
        if alertas:
            repo.gravar_campos(id_nfse, {"MENSAGEM_RETORNO": f"Alertas: {alertas}"[:4000]}, agora())
        return

    mensagem = _erros(resp)
    campos = {"STATUS": REJEITADA, "MENSAGEM_RETORNO": mensagem[:4000]}
    if "E0014" in mensagem:
        # Série/número já usados em outra DPS (ex.: emissão pelo Emissor
        # Nacional): libera o número para a próxima tentativa reservar outro.
        campos.update({"NUMERO_DPS": None, "ID_DPS": None})
        mensagem += " O sistema vai usar o próximo número na próxima tentativa."
    repo.gravar_campos(id_nfse, campos, agora())
    raise NfseErro(f"NFS-e rejeitada: {mensagem}")


def cancelar(id_nfse: int, motivo: str, cod_motivo: int = 1) -> None:
    repo = NfseRepository()
    nota = repo.buscar(id_nfse)
    emit = EmitenteRepository().buscar(nota.ID_EMITENTE)
    if emit is None:
        raise NfseErro("Emitente da nota não encontrado.")
    cert = _cert_emitente(emit)
    chave = nota.CHAVE_ACESSO
    ambiente = int(nota.AMBIENTE)

    ident = f"PRE{chave}101101"
    ped = etree.Element(f"{{{NS}}}pedRegEvento", nsmap={None: NS})
    ped.set("versao", VERSAO)
    inf = _sub(ped, "infPedReg")
    inf.set("Id", ident)
    _sub(inf, "tpAmb", ambiente)
    _sub(inf, "verAplic", VER_APLIC)
    dh = datetime.now(_FUSO_BR).replace(tzinfo=None) - timedelta(minutes=1)
    _sub(inf, "dhEvento", dh.strftime("%Y-%m-%dT%H:%M:%S-03:00"))
    _sub(inf, "CNPJAutor", emit.CNPJ)
    _sub(inf, "chNFSe", chave)
    ev = _sub(inf, "e101101")
    _sub(ev, "xDesc", "Cancelamento de NFS-e")
    _sub(ev, "cMotivo", cod_motivo)
    _sub(ev, "xMotivo", _limpo(motivo, 255))

    xml = assinar(ped, ident, cert)
    validar_xsd(xml, "pedRegEvento_v1.01.xsd", ambiente)

    try:
        resp = _req("POST", f"{SEFIN[ambiente]}/nfse/{chave}/eventos", cert,
                    {"pedidoRegistroEventoXmlGZipB64": _gz_b64(xml)})
    except ConnectionError as ex:
        raise NfseErro(f"{ex} Tente o cancelamento de novo.")

    if resp.status_code in (200, 201):
        corpo = resp.json()
        xml_ev = ""
        for k in ("eventoXmlGZipB64", "EventoXmlGZipB64"):
            if corpo.get(k):
                xml_ev = _de_gz_b64(corpo[k])
        repo.gravar_campos(id_nfse, {
            "STATUS": CANCELADA,
            "MENSAGEM_RETORNO": f"Cancelada: {motivo}"[:4000] + (f"\n{xml_ev}" if xml_ev else ""),
        }, agora())
        return

    raise NfseErro(f"Cancelamento recusado: {_erros(resp)}")


def baixar_danfse(id_nfse: int) -> bytes:
    """A API nacional de DANFSe foi suspensa (NT 008/2026): o PDF é gerado
    localmente a partir do XML autorizado."""
    from integracoes.danfse import gerar_pdf

    repo = NfseRepository()
    xml = repo.buscar_xml(id_nfse)
    if not xml or not xml["XML_NFSE"]:
        raise NfseErro("XML da NFS-e autorizada não encontrado.")
    nota = repo.buscar(id_nfse)
    return gerar_pdf(xml["XML_NFSE"], cancelada=nota.STATUS == CANCELADA,
                     homologacao=int(nota.AMBIENTE) == 2)
