"""Autenticação da API aberta: OAuth2 client credentials.

1. A integração troca client_id + client_secret por um access token
   (POST /v1/auth/token), um JWT válido por 1 hora.
2. Cada requisição manda `Authorization: Bearer <token>`.
3. A cada requisição o token é conferido (assinatura, validade, público) e
   a credencial é relida do banco: credencial inativada, excluída ou com o
   IP fora da lista perde o acesso na hora. Os escopos valem pela
   interseção do token com a credencial atual.

O token da API aberta tem `aud` próprio: não serve nas rotas internas do
sistema, e o token de usuário do sistema não serve aqui.
"""

import ipaddress
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Request, Security
from fastapi.openapi.models import OAuthFlows
from fastapi.security import OAuth2, SecurityScopes

from api_v1.erros import ErroApi
from cfg.config import Config
from infra.repositories.apiRepository import ApiRepository
from infra.schema import agora
from models.apiCliente import ESCOPOS
from views.apiCliente import ips_validos, secret_confere

AUDIENCIA = "zion-nfse-api-v1"
EXPIRACAO_TOKEN = 3600          # segundos
LIMITE_POR_MINUTO = 120         # requisições por credencial
LIMITE_TOKEN_POR_MINUTO = 10    # pedidos de token por IP

URL_BASE = (f"{Config.API_PUBLIC_URL}/v1" if Config.API_PUBLIC_URL else "/v1")

# Esquema OAuth2 (client credentials): documenta a autenticação e habilita o
# botão "Authorize" do /v1/docs. Lê o cabeçalho Authorization.
oauth2 = OAuth2(
    flows=OAuthFlows(clientCredentials={"tokenUrl": f"{URL_BASE}/auth/token", "scopes": ESCOPOS}),
    scheme_name="OAuth2",
    description="Troque client_id + client_secret por um access token em POST /v1/auth/token "
                "e envie `Authorization: Bearer <access_token>`.",
    auto_error=False,
)


# --------------------------------------------------------------- rate limit
class _Janela:
    """Janela deslizante de 60 s em memória (o serviço roda com 1 worker)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._eventos = defaultdict(deque)

    def registrar(self, chave: str, limite: int) -> tuple:
        """(permitido, restantes, segundos_para_liberar)."""
        agora_s = time.monotonic()
        with self._lock:
            fila = self._eventos[chave]
            while fila and agora_s - fila[0] >= 60:
                fila.popleft()
            if len(fila) >= limite:
                return False, 0, max(1, int(60 - (agora_s - fila[0])) + 1)
            fila.append(agora_s)
            return True, limite - len(fila), 0


_janela = _Janela()


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _ip_permitido(ip: str, permitidos) -> bool:
    redes = ips_validos(permitidos)
    if not redes:
        return True
    try:
        endereco = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(endereco in r for r in redes)


# -------------------------------------------------------------------- token
def emitir_token(request: Request, client_id: str, client_secret: str, escopo_pedido: str = "") -> dict:
    ip = _ip(request)
    ok, _, espera = _janela.registrar(f"token:{ip}", LIMITE_TOKEN_POR_MINUTO)
    if not ok:
        raise ErroApi(429, "limite_excedido",
                      f"Muitos pedidos de token. Tente de novo em {espera} s.",
                      cabecalhos={"Retry-After": str(espera)})

    repo = ApiRepository()
    cli = repo.buscar_por_client_id((client_id or "").strip()) if client_id else None
    if cli is None or not secret_confere(client_secret or "", cli["SECRET_HASH"]):
        raise ErroApi(401, "credencial_invalida", "client_id ou client_secret inválido.")
    if not int(cli["ATIVO"]):
        raise ErroApi(401, "credencial_inativa", "Esta credencial está desativada.")
    if not _ip_permitido(ip, cli["IPS_PERMITIDOS"]):
        raise ErroApi(403, "ip_nao_permitido", f"O IP {ip} não está liberado para esta credencial.")

    permitidos = set((cli["ESCOPOS"] or "").split())
    pedidos = set((escopo_pedido or "").split())
    if pedidos - permitidos:
        raise ErroApi(400, "escopo_invalido",
                      "Escopo não liberado para esta credencial: " + " ".join(sorted(pedidos - permitidos)))
    escopos = sorted(pedidos or permitidos)

    momento = datetime.now(timezone.utc)
    token = jwt.encode({
        "iss": "zion-nfse",
        "aud": AUDIENCIA,
        "sub": str(cli["ID_API_CLIENTE"]),
        "cid": cli["CLIENT_ID"],
        "scope": " ".join(escopos),
        "jti": secrets.token_hex(8),
        "iat": momento,
        "exp": momento + timedelta(seconds=EXPIRACAO_TOKEN),
    }, Config.SECRET_KEY, algorithm=Config.JWT_ALGORITHM)
    repo.registrar_uso(cli["ID_API_CLIENTE"], agora(), ip)
    return {"access_token": token, "token_type": "Bearer", "expires_in": EXPIRACAO_TOKEN,
            "scope": " ".join(escopos)}


class ClienteApi:
    """Quem está chamando (disponível em request.state.cliente_api)."""

    def __init__(self, id_api_cliente: int, client_id: str, nome: str, escopos: set):
        self.ID_API_CLIENTE = id_api_cliente
        self.CLIENT_ID = client_id
        self.NOME = nome
        self.ESCOPOS = escopos


def cliente_api(request: Request, security_scopes: SecurityScopes,
                authorization: str = Depends(oauth2)) -> ClienteApi:
    esquema, _, token = (authorization or "").partition(" ")
    if esquema.lower() != "bearer" or not token.strip():
        raise ErroApi(401, "nao_autenticado",
                      "Envie o cabeçalho Authorization: Bearer <access_token>.",
                      cabecalhos={"WWW-Authenticate": "Bearer"})
    atual = getattr(request.state, "cliente_api", None)
    if atual is None:
        atual = _autenticar(request, token.strip())
    faltam = [e for e in security_scopes.scopes if e not in atual.ESCOPOS]
    if faltam:
        raise ErroApi(403, "escopo_insuficiente",
                      "Esta credencial não tem a permissão: " + ", ".join(faltam),
                      cabecalhos={"WWW-Authenticate": f'Bearer error="insufficient_scope", '
                                                      f'scope="{" ".join(security_scopes.scopes)}"'})
    return atual


def _autenticar(request: Request, token: str) -> ClienteApi:
    try:
        dados = jwt.decode(token, Config.SECRET_KEY, algorithms=[Config.JWT_ALGORITHM],
                           audience=AUDIENCIA, options={"require": ["exp", "aud", "sub"]})
    except jwt.ExpiredSignatureError:
        raise ErroApi(401, "token_expirado", "Token expirado. Peça um novo em /v1/auth/token.",
                      cabecalhos={"WWW-Authenticate": 'Bearer error="invalid_token"'})
    except jwt.InvalidTokenError:
        raise ErroApi(401, "token_invalido", "Token inválido.",
                      cabecalhos={"WWW-Authenticate": 'Bearer error="invalid_token"'})

    repo = ApiRepository()
    cli = repo.buscar_cliente(int(dados["sub"]))
    if cli is None or cli["CLIENT_ID"] != dados.get("cid") or not int(cli["ATIVO"]):
        raise ErroApi(401, "credencial_inativa", "Credencial desativada ou excluída.")
    ip = _ip(request)
    if not _ip_permitido(ip, cli["IPS_PERMITIDOS"]):
        raise ErroApi(403, "ip_nao_permitido", f"O IP {ip} não está liberado para esta credencial.")

    ok, restantes, espera = _janela.registrar(f"cli:{cli['ID_API_CLIENTE']}", LIMITE_POR_MINUTO)
    request.state.limite = (LIMITE_POR_MINUTO, restantes)
    if not ok:
        raise ErroApi(429, "limite_excedido",
                      f"Limite de {LIMITE_POR_MINUTO} requisições por minuto atingido. "
                      f"Tente de novo em {espera} s.",
                      cabecalhos={"Retry-After": str(espera)})

    escopos = set((dados.get("scope") or "").split()) & set((cli["ESCOPOS"] or "").split())
    atual = ClienteApi(cli["ID_API_CLIENTE"], cli["CLIENT_ID"], cli["NOME"], escopos)
    request.state.cliente_api = atual
    # Último uso: no máximo 1 gravação por minuto por credencial.
    ultimo = cli["ULTIMO_USO_EM"]
    if ultimo is None or (agora() - ultimo).total_seconds() > 60:
        repo.registrar_uso(cli["ID_API_CLIENTE"], agora(), ip)
    return atual


def escopo(*necessarios: str):
    """Uso na rota: `cli: ClienteApi = escopo("clientes:ler")`."""
    return Security(cliente_api, scopes=list(necessarios))
