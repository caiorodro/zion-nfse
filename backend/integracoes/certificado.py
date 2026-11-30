"""Certificado A1 do emitente (e-CNPJ) para mTLS e assinatura XML.

- CERT_MODO=windows -> localiza o certificado instalado (CurrentUser\\My e
  LocalMachine\\My) pelo número de série e exporta via PowerShell para um .pfx
  temporário (mesma técnica do robo_nfe do Zion Adm). Só para dev no Windows.
- CERT_MODO=arquivo -> lê CERT_PFX_PATH + CERT_PFX_SENHA (servidor Linux).

Vários emitentes: quem tem certificado próprio enviado pela tela
(tb_emitente.CERT_ARQUIVO, em backend/certs/, senha cifrada em CERT_SENHA)
usa esse arquivo; quem não tem usa o certificado do .env acima.

`carregar(emit)` devolve um objeto com a chave privada, o certificado e a
cadeia (cryptography), em cache no processo. `arquivos_pem(c)` grava cert/chave
em PEM temporários para o `requests` (cert=(...)) e apaga ao sair.
"""

import os
import secrets
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from base.cripto import decifrar
from cfg.config import Config

PASTA_CERTS = Path(__file__).resolve().parent.parent / "certs"

_PS_EXPORT = r"""
$ErrorActionPreference = 'Stop'
$serial = '{serial}'.TrimStart('0')
$alvo = @(Get-ChildItem -Path Cert:\CurrentUser\My, Cert:\LocalMachine\My -ErrorAction SilentlyContinue |
    Where-Object {{ $_.SerialNumber.TrimStart('0') -eq $serial }} |
    Sort-Object NotAfter -Descending)
if ($alvo.Count -eq 0) {{ throw "Certificado com numero de serie {serial} nao encontrado" }}
if (-not $alvo[0].HasPrivateKey) {{ throw "Certificado {serial} sem chave privada nesta maquina" }}
$senha = ConvertTo-SecureString -String '{senha}' -Force -AsPlainText
Export-PfxCertificate -Cert $alvo[0] -FilePath '{saida}' -Password $senha -ChainOption BuildChain | Out-Null
Write-Output "OK"
"""


class CertificadoErro(Exception):
    pass


@dataclass
class Certificado:
    chave: object
    cert: object
    cadeia: list

    @property
    def titular(self) -> str:
        attrs = self.cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        return attrs[0].value if attrs else self.cert.subject.rfc4514_string()

    @property
    def cnpj(self) -> str:
        # e-CNPJ: o CN termina em ":<CNPJ>"
        cn = self.titular
        return "".join(c for c in cn.split(":")[-1] if c.isdigit()) if ":" in cn else ""

    @property
    def validade(self) -> datetime:
        try:
            return self.cert.not_valid_after_utc
        except AttributeError:  # cryptography < 42
            return self.cert.not_valid_after.replace(tzinfo=timezone.utc)

    @property
    def vencido(self) -> bool:
        return self.validade < datetime.now(timezone.utc)

    def cert_pem(self) -> bytes:
        return self.cert.public_bytes(serialization.Encoding.PEM)

    def chave_pem(self) -> bytes:
        return self.chave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )


_cache: dict = {}
_lock = threading.Lock()


def _ler_pfx(conteudo: bytes, senha: str) -> Certificado:
    try:
        chave, cert, cadeia = pkcs12.load_key_and_certificates(
            conteudo, senha.encode() if senha else None
        )
    except ValueError as ex:
        raise CertificadoErro(f"Não foi possível abrir o .pfx (senha incorreta?): {ex}")
    if chave is None or cert is None:
        raise CertificadoErro("O .pfx não contém chave privada e certificado.")
    return Certificado(chave=chave, cert=cert, cadeia=list(cadeia or []))


def _exportar_windows() -> Certificado:
    if os.name != "nt":
        raise CertificadoErro("CERT_MODO=windows só funciona no Windows. Use CERT_MODO=arquivo.")
    if not Config.CERT_SERIAL:
        raise CertificadoErro("Defina CERT_SERIAL no .env.")

    senha = secrets.token_urlsafe(18)
    fd, saida = tempfile.mkstemp(suffix=".pfx")
    os.close(fd)
    try:
        script = _PS_EXPORT.format(serial=Config.CERT_SERIAL, senha=senha, saida=saida)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0 or "OK" not in (proc.stdout or ""):
            raise CertificadoErro(
                "Falha ao exportar o certificado do Windows. Confira o CERT_SERIAL e "
                f"se a chave é exportável (A1). {(proc.stderr or proc.stdout).strip()[:300]}"
            )
        return _ler_pfx(Path(saida).read_bytes(), senha)
    finally:
        try:
            os.remove(saida)
        except OSError:
            pass


def ler_pfx(conteudo: bytes, senha: str) -> Certificado:
    """Abre um .pfx em memória (validação do upload pela tela)."""
    return _ler_pfx(conteudo, senha)


def _carregar_env() -> Certificado:
    if Config.CERT_MODO == "windows":
        return _exportar_windows()
    caminho = Path(Config.CERT_PFX_PATH)
    if not caminho.is_absolute():
        caminho = Path(__file__).resolve().parent.parent / caminho
    if not Config.CERT_PFX_PATH or not caminho.exists():
        raise CertificadoErro(f"Arquivo do certificado não encontrado: {caminho}")
    return _ler_pfx(caminho.read_bytes(), Config.CERT_PFX_SENHA)


def _carregar_emitente(emit) -> Certificado:
    caminho = PASTA_CERTS / emit.CERT_ARQUIVO
    if not caminho.exists():
        raise CertificadoErro(
            f"Certificado do emitente não encontrado ({emit.CERT_ARQUIVO}). Envie o .pfx de novo."
        )
    senha = decifrar(emit.CERT_SENHA)
    if emit.CERT_SENHA and not senha:
        raise CertificadoErro(
            "Não foi possível abrir a senha guardada do certificado (a SECRET_KEY mudou?). "
            "Envie o .pfx de novo."
        )
    return _ler_pfx(caminho.read_bytes(), senha)


def proprio(emit) -> bool:
    """O emitente tem certificado próprio (enviado pela tela)?"""
    return bool(emit is not None and getattr(emit, "CERT_ARQUIVO", None))


def carregar(emit=None, forcar: bool = False) -> Certificado:
    """Certificado do emitente (o próprio, se houver; senão o do .env)."""
    if proprio(emit):
        caminho = PASTA_CERTS / emit.CERT_ARQUIVO
        try:
            versao = caminho.stat().st_mtime_ns
        except OSError:
            versao = 0
        chave = f"emit:{emit.ID_EMITENTE}:{emit.CERT_ARQUIVO}:{versao}"
    else:
        chave = "env"

    with _lock:
        if not forcar and chave in _cache:
            return _cache[chave]
        cert = _carregar_emitente(emit) if proprio(emit) else _carregar_env()
        _cache[chave] = cert
        return cert


def confere_cnpj(c: Certificado, cnpj: str) -> None:
    """e-CNPJ precisa ser da mesma empresa (raiz do CNPJ) do emitente."""
    if c.cnpj and cnpj and c.cnpj[:8] != cnpj[:8]:
        raise CertificadoErro(
            f"O certificado é do CNPJ {c.cnpj}, de outra empresa que não o emitente ({cnpj}). "
            "Envie o certificado deste emitente na tela Emitentes."
        )


@contextmanager
def arquivos_pem(c: Certificado):
    """(caminho_cert, caminho_chave) temporários para requests/mTLS."""
    arquivos = []
    try:
        for dados in (c.cert_pem() + b"".join(
            x.public_bytes(serialization.Encoding.PEM) for x in c.cadeia
        ), c.chave_pem()):
            fd, caminho = tempfile.mkstemp(suffix=".pem")
            with os.fdopen(fd, "wb") as f:
                f.write(dados)
            arquivos.append(caminho)
        yield arquivos[0], arquivos[1]
    finally:
        for caminho in arquivos:
            try:
                os.remove(caminho)
            except OSError:
                pass


def status_certificado(emit=None, forcar: bool = False) -> dict:
    origem = "proprio" if proprio(emit) else "servidor"
    try:
        c = carregar(emit, forcar=forcar)
    except CertificadoErro as ex:
        return {"ok": False, "mensagem": str(ex), "origem": origem}
    st = {
        "ok": not c.vencido,
        "titular": c.titular,
        "cnpj": c.cnpj,
        "validade": c.validade.strftime("%d/%m/%Y"),
        "mensagem": "Certificado vencido." if c.vencido else "Certificado válido.",
        "origem": origem,
    }
    if emit is not None:
        try:
            confere_cnpj(c, emit.CNPJ)
        except CertificadoErro as ex:
            st["ok"] = False
            st["mensagem"] = str(ex)
    return st
