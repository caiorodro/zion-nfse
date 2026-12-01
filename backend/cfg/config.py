"""Configuração central do serviço Zion NFS-e."""

import os

from base.env import load_env

load_env()


class Config:
    # Segredo de assinatura dos tokens JWT — vem do .env.
    SECRET_KEY = os.getenv("SECRET_KEY", "zion-nfse-dev-secret")

    JWT_ALGORITHM = "HS256"
    TOKEN_EXPIRACAO_DIAS = 2

    API_HOST = os.getenv("API_HOST", "0.0.0.0")
    API_PORT = int(os.getenv("API_PORT", "8020"))

    # Senha do usuário "admin" criado na primeira subida (tb_usuario vazia).
    ADMIN_SENHA_INICIAL = os.getenv("ADMIN_SENHA_INICIAL", "zion")

    # ------------------------------------------------------------ certificado
    # Certificado A1 do emitente (e-CNPJ), usado no mTLS e na assinatura da DPS.
    #   windows -> localizado no repositório do Windows pelo número de série
    #              (CERT_SERIAL) e exportado para um .pfx temporário (dev).
    #   arquivo -> CERT_PFX_PATH + CERT_PFX_SENHA (produção / Linux).
    CERT_MODO = os.getenv("CERT_MODO", "arquivo").strip().lower()
    CERT_SERIAL = os.getenv("CERT_SERIAL", "").replace(" ", "")
    CERT_PFX_PATH = os.getenv("CERT_PFX_PATH", "")
    CERT_PFX_SENHA = os.getenv("CERT_PFX_SENHA", "")

    # ------------------------------------------------------------------ Cora
    # Integração Direta (mTLS). Certificado e chave são os gerados no app Cora
    # em "Conta > Integrações via APIs" — NÃO é o e-CNPJ.
    #
    # Ou Parceria Cora (OAuth): CORA_CLIENT_ID "app-..." + CORA_CLIENT_SECRET.
    # Exige um consentimento único do titular da conta ("Conectar Cora"), que
    # volta em CORA_REDIRECT_URI (cadastrada no app Cora); o refresh token
    # fica guardado no banco (tb_config).
    CORA_AMBIENTE = os.getenv("CORA_AMBIENTE", "producao").strip().lower()
    CORA_CLIENT_ID = os.getenv("CORA_CLIENT_ID", "")
    CORA_CLIENT_SECRET = os.getenv("CORA_CLIENT_SECRET", "")
    CORA_REDIRECT_URI = os.getenv("CORA_REDIRECT_URI", "")
    CORA_CERT_PATH = os.getenv("CORA_CERT_PATH", "")
    CORA_KEY_PATH = os.getenv("CORA_KEY_PATH", "")
    # Para onde o navegador volta depois do consentimento (tela do front).
    FRONT_URL = os.getenv("FRONT_URL", "http://127.0.0.1:8565")

    # URL pública desta API (ex.: https://nfse.zionpdv.net.br/api). Usada no
    # webhook da InfinitePay; sem ela, as cobranças são criadas mas o
    # pagamento não volta sozinho para o sistema.
    API_PUBLIC_URL = os.getenv("API_PUBLIC_URL", "").strip().rstrip("/")

    @classmethod
    def cora_parceria(cls) -> bool:
        return bool(cls.CORA_CLIENT_SECRET)

    @classmethod
    def cora_base_url(cls) -> str:
        stage = cls.CORA_AMBIENTE == "stage"
        if cls.cora_parceria():
            # Endereço dedicado a parceiros desde 04/12/2026 (antes api[.stage].cora.com.br).
            return "https://partners.stage.cora.com.br" if stage else "https://partners.cora.com.br"
        if stage:
            return "https://matls-clients.api.stage.cora.com.br"
        return "https://matls-clients.api.cora.com.br"

    # CORS: "*" em dev; em produção, o domínio do front (separe por vírgula).
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
