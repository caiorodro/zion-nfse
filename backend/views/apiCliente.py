"""Credenciais da API aberta: cadastro pela tela do sistema (usuário logado).

O client_secret é gerado aqui, mostrado uma única vez (na criação ou ao
gerar um novo) e guardado só como hash (HMAC-SHA256 com a SECRET_KEY).
"""

import hashlib
import hmac
import ipaddress
import secrets
from datetime import timedelta

from fastapi import HTTPException, status

from cfg.config import Config
from infra.repositories.apiRepository import ApiRepository
from infra.schema import agora
from models.apiCliente import ESCOPOS, ApiCliente


def _erro(msg: str, codigo=status.HTTP_400_BAD_REQUEST):
    raise HTTPException(status_code=codigo, detail=msg)


def hash_secret(secret: str) -> str:
    return hmac.new(Config.SECRET_KEY.encode(), (secret or "").encode(), hashlib.sha256).hexdigest()


def secret_confere(secret: str, guardado: str) -> bool:
    return hmac.compare_digest(hash_secret(secret), guardado or "")


def _novo_secret() -> str:
    return "zns_" + secrets.token_urlsafe(32)


def _novo_client_id() -> str:
    return "zn_" + secrets.token_hex(10)


def ips_validos(texto) -> list:
    """Lista de IPs/redes (CIDR) a partir do texto separado por vírgula."""
    redes = []
    for parte in (texto or "").replace(";", ",").split(","):
        parte = parte.strip()
        if not parte:
            continue
        try:
            redes.append(ipaddress.ip_network(parte, strict=False))
        except ValueError:
            _erro(f"IP ou rede inválida: {parte}")
    return redes


class ApiClienteView:
    def __init__(self):
        self._repo = ApiRepository()

    def _para_dict(self, r: dict, uso: dict = None) -> dict:
        escopos = [e for e in (r["ESCOPOS"] or "").split() if e]
        u = (uso or {}).get(r["ID_API_CLIENTE"]) or {}
        return {
            "ID_API_CLIENTE": r["ID_API_CLIENTE"],
            "NOME": r["NOME"],
            "CLIENT_ID": r["CLIENT_ID"],
            "SECRET_MASCARADO": f'zns_…{r["SECRET_FINAL"] or ""}',
            "ESCOPOS": escopos,
            "IPS_PERMITIDOS": r["IPS_PERMITIDOS"],
            "ATIVO": int(r["ATIVO"]),
            "CRIADO_EM": r["CRIADO_EM"].strftime("%d/%m/%Y %H:%M") if r["CRIADO_EM"] else None,
            "ULTIMO_USO_EM": r["ULTIMO_USO_EM"].strftime("%d/%m/%Y %H:%M") if r["ULTIMO_USO_EM"] else None,
            "ULTIMO_IP": r["ULTIMO_IP"],
            "REQUISICOES_30D": int(u.get("N") or 0),
            "ERROS_30D": int(u.get("ERROS") or 0),
        }

    def escopos(self) -> list:
        return [{"ESCOPO": k, "DESCRICAO": v} for k, v in ESCOPOS.items()]

    def listar(self) -> dict:
        uso = {u["ID_API_CLIENTE"]: u for u in self._repo.resumo_uso(agora() - timedelta(days=30))}
        return {
            "itens": [self._para_dict(r, uso) for r in self._repo.listar_clientes()],
            "escopos": self.escopos(),
            "url_base": f"{Config.API_PUBLIC_URL}/v1" if Config.API_PUBLIC_URL else "/v1",
            "url_docs": f"{Config.API_PUBLIC_URL}/v1/docs" if Config.API_PUBLIC_URL else "/v1/docs",
        }

    def _exige(self, id_api_cliente: int) -> dict:
        r = self._repo.buscar_cliente(id_api_cliente)
        if r is None:
            _erro("Credencial não encontrada.", status.HTTP_404_NOT_FOUND)
        return r

    def _normalizar(self, c: ApiCliente) -> dict:
        nome = " ".join((c.NOME or "").split())[:100]
        if not nome:
            _erro("Informe um nome para a integração (ex.: \"ERP da loja\").")
        escopos = list(dict.fromkeys(e for e in (c.ESCOPOS or []) if e))
        invalidos = [e for e in escopos if e not in ESCOPOS]
        if invalidos:
            _erro("Escopo inválido: " + ", ".join(invalidos))
        if not escopos:
            _erro("Marque ao menos uma permissão.")
        ips = ", ".join(str(r) for r in ips_validos(c.IPS_PERMITIDOS)) or None
        return {"NOME": nome, "ESCOPOS": " ".join(escopos), "IPS_PERMITIDOS": ips,
                "ATIVO": 1 if c.ATIVO else 0}

    def salvar(self, c: ApiCliente, id_usuario: int) -> dict:
        dados = self._normalizar(c)
        if c.ID_API_CLIENTE:
            self._exige(c.ID_API_CLIENTE)
            self._repo.atualizar_cliente(c.ID_API_CLIENTE, {**dados, "ATUALIZADO_EM": agora()})
            return self._para_dict(self._exige(c.ID_API_CLIENTE))

        secret = _novo_secret()
        novo = self._repo.inserir_cliente({
            **dados, "CLIENT_ID": _novo_client_id(), "SECRET_HASH": hash_secret(secret),
            "SECRET_FINAL": secret[-4:], "CRIADO_EM": agora(), "CRIADO_POR": id_usuario,
        })
        # Único momento em que o secret aparece.
        return {**self._para_dict(self._exige(novo)), "CLIENT_SECRET": secret}

    def gerar_secret(self, id_api_cliente: int) -> dict:
        """Troca o secret: o antigo para de funcionar na hora (os tokens já
        emitidos continuam até expirar, no máximo 1 hora)."""
        self._exige(id_api_cliente)
        secret = _novo_secret()
        self._repo.atualizar_cliente(id_api_cliente, {
            "SECRET_HASH": hash_secret(secret), "SECRET_FINAL": secret[-4:], "ATUALIZADO_EM": agora(),
        })
        return {**self._para_dict(self._exige(id_api_cliente)), "CLIENT_SECRET": secret}

    def excluir(self, id_api_cliente: int) -> None:
        self._exige(id_api_cliente)
        self._repo.deletar_cliente(id_api_cliente)

    def log(self, id_api_cliente: int = 0, limite: int = 100) -> list:
        limite = max(1, min(int(limite or 100), 500))
        return [
            {**r, "DATA_HORA": r["DATA_HORA"].strftime("%d/%m/%Y %H:%M:%S")}
            for r in self._repo.listar_log(id_api_cliente, limite)
        ]
