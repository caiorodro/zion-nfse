"""Garantia de esquema na subida do serviço (mesmo padrão do Zion Adm).

Tabelas novas vão em `_TABELAS` (CREATE TABLE IF NOT EXISTS); colunas novas em
tabelas existentes vão em `_COLUNAS_DINAMICAS`. Depois cria os registros
iniciais: usuário admin e o primeiro emitente (EMPRESA EXEMPLO LTDA),
marca um emitente padrão e associa as notas antigas a ele.
"""

import sys
from datetime import datetime

from infra import db

_TABELAS = [
    """CREATE TABLE IF NOT EXISTS tb_usuario (
        ID_USUARIO     INT          NOT NULL AUTO_INCREMENT,
        LOGIN          VARCHAR(50)  NOT NULL,
        SENHA          VARCHAR(255) NOT NULL,
        NOME_USUARIO   VARCHAR(100) NOT NULL DEFAULT '',
        ATIVO          TINYINT      NOT NULL DEFAULT 1,
        PRIMARY KEY (ID_USUARIO),
        UNIQUE KEY uq_usuario_login (LOGIN)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Emitente (prestador). Uma linha só. Os campos de endereço também servem
    # de endereço padrão para tomadores sem endereço conhecido.
    """CREATE TABLE IF NOT EXISTS tb_emitente (
        ID_EMITENTE            INT           NOT NULL AUTO_INCREMENT,
        CNPJ                   VARCHAR(14)   NOT NULL,
        RAZAO_SOCIAL           VARCHAR(150)  NOT NULL DEFAULT '',
        NOME_FANTASIA          VARCHAR(150)  NULL,
        INSCRICAO_MUNICIPAL    VARCHAR(20)   NULL,
        ENDERECO               VARCHAR(200)  NULL,
        NUMERO_ENDERECO        VARCHAR(12)   NULL,
        COMPLEMENTO            VARCHAR(60)   NULL,
        BAIRRO                 VARCHAR(100)  NULL,
        CEP                    VARCHAR(8)    NULL,
        MUNICIPIO              VARCHAR(80)   NULL,
        COD_MUNICIPIO          VARCHAR(7)    NULL,
        UF                     VARCHAR(2)    NULL,
        EMAIL                  VARCHAR(120)  NULL,
        TELEFONE               VARCHAR(20)   NULL,
        OPCAO_SIMPLES          TINYINT       NOT NULL DEFAULT 1,
        REGIME_ESPECIAL        TINYINT       NOT NULL DEFAULT 0,
        AMBIENTE_NFSE          TINYINT       NOT NULL DEFAULT 2,
        SERIE_DPS              VARCHAR(5)    NOT NULL DEFAULT '1',
        ULTIMO_NUMERO_DPS      BIGINT        NOT NULL DEFAULT 0,
        COD_TRIB_NACIONAL      VARCHAR(6)    NULL,
        COD_TRIB_MUNICIPAL     VARCHAR(20)   NULL,
        COD_NBS                VARCHAR(9)    NULL,
        ALIQUOTA_ISS           DECIMAL(5,2)  NOT NULL DEFAULT 0,
        DESCRICAO_SERVICO      VARCHAR(2000) NULL,
        PRIMARY KEY (ID_EMITENTE)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    """CREATE TABLE IF NOT EXISTS tb_cliente (
        ID_CLIENTE       INT           NOT NULL AUTO_INCREMENT,
        RAZAO_SOCIAL     VARCHAR(150)  NOT NULL,
        NOME_FANTASIA    VARCHAR(150)  NULL,
        CNPJ             VARCHAR(14)   NULL,
        ENDERECO         VARCHAR(200)  NULL,
        NUMERO_ENDERECO  VARCHAR(12)   NULL,
        COMPLEMENTO      VARCHAR(60)   NULL,
        BAIRRO           VARCHAR(100)  NULL,
        CEP              VARCHAR(8)    NULL,
        MUNICIPIO        VARCHAR(80)   NULL,
        COD_MUNICIPIO    VARCHAR(7)    NULL,
        UF               VARCHAR(2)    NULL,
        EMAIL            VARCHAR(120)  NULL,
        TELEFONE         VARCHAR(20)   NULL,
        ORIGEM           VARCHAR(20)   NOT NULL DEFAULT 'MANUAL',
        CRIADO_EM        DATETIME      NOT NULL,
        ATUALIZADO_EM    DATETIME      NOT NULL,
        PRIMARY KEY (ID_CLIENTE),
        KEY ix_cliente_cnpj (CNPJ),
        KEY ix_cliente_razao (RAZAO_SOCIAL)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Entradas (CREDIT) baixadas do extrato do Cora. CORA_ID = entry id.
    """CREATE TABLE IF NOT EXISTS tb_recebimento (
        ID_RECEBIMENTO     BIGINT        NOT NULL AUTO_INCREMENT,
        CORA_ID            VARCHAR(80)   NOT NULL,
        CORA_TRANSACAO_ID  VARCHAR(80)   NULL,
        DATA_RECEBIMENTO   DATETIME      NOT NULL,
        VALOR              DECIMAL(15,2) NOT NULL DEFAULT 0,
        TIPO_TRANSACAO     VARCHAR(30)   NULL,
        DESCRICAO          VARCHAR(255)  NULL,
        NOME_PAGADOR       VARCHAR(150)  NULL,
        DOC_PAGADOR        VARCHAR(14)   NULL,
        ID_CLIENTE         INT           NULL,
        ID_NFSE            BIGINT        NULL,
        IGNORADO           TINYINT       NOT NULL DEFAULT 0,
        CRIADO_EM          DATETIME      NOT NULL,
        PRIMARY KEY (ID_RECEBIMENTO),
        UNIQUE KEY uq_recebimento_cora (CORA_ID),
        KEY ix_recebimento_doc (DOC_PAGADOR),
        KEY ix_recebimento_data (DATA_RECEBIMENTO)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # NFS-e. STATUS: 0 rascunho, 1 autorizada, 2 rejeitada, 3 cancelada.
    """CREATE TABLE IF NOT EXISTS tb_nfse (
        ID_NFSE             BIGINT        NOT NULL AUTO_INCREMENT,
        ID_CLIENTE          INT           NOT NULL,
        ID_RECEBIMENTO      BIGINT        NULL,
        AMBIENTE            TINYINT       NOT NULL DEFAULT 2,
        SERIE_DPS           VARCHAR(5)    NULL,
        NUMERO_DPS          BIGINT        NULL,
        ID_DPS              VARCHAR(60)   NULL,
        DATA_COMPETENCIA    DATE          NOT NULL,
        DATA_EMISSAO        DATETIME      NULL,
        VALOR_SERVICO       DECIMAL(15,2) NOT NULL DEFAULT 0,
        ALIQUOTA_ISS        DECIMAL(5,2)  NOT NULL DEFAULT 0,
        VALOR_ISS           DECIMAL(15,2) NOT NULL DEFAULT 0,
        COD_TRIB_NACIONAL   VARCHAR(6)    NULL,
        COD_TRIB_MUNICIPAL  VARCHAR(20)   NULL,
        COD_NBS             VARCHAR(9)    NULL,
        DESCRICAO_SERVICO   VARCHAR(2000) NOT NULL DEFAULT '',
        STATUS              TINYINT       NOT NULL DEFAULT 0,
        CHAVE_ACESSO        VARCHAR(50)   NULL,
        NUMERO_NFSE         VARCHAR(20)   NULL,
        XML_DPS             LONGTEXT      NULL,
        XML_NFSE            LONGTEXT      NULL,
        MENSAGEM_RETORNO    TEXT          NULL,
        CRIADO_EM           DATETIME      NOT NULL,
        ATUALIZADO_EM       DATETIME      NOT NULL,
        PRIMARY KEY (ID_NFSE),
        KEY ix_nfse_cliente (ID_CLIENTE),
        KEY ix_nfse_status (STATUS),
        UNIQUE KEY uq_nfse_chave (CHAVE_ACESSO)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Chave/valor para estado de integrações (ex.: refresh token do Cora).
    """CREATE TABLE IF NOT EXISTS tb_config (
        CHAVE          VARCHAR(80)   NOT NULL,
        VALOR          TEXT          NULL,
        ATUALIZADO_EM  DATETIME      NOT NULL,
        PRIMARY KEY (CHAVE)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Contas a receber (TIPO 'R') e a pagar (TIPO 'P').
    # STATUS: 0 aberta, 1 paga, 2 cancelada ("vencida" = aberta com
    # vencimento passado, calculado na leitura).
    # ORIGEM: MANUAL | NFSE | CORA | INFINITEPAY.
    # ID_EXTERNO: id da movimentação no banco (débito do Cora), para não
    # lançar a mesma saída duas vezes.
    """CREATE TABLE IF NOT EXISTS tb_conta (
        ID_CONTA         BIGINT        NOT NULL AUTO_INCREMENT,
        TIPO             CHAR(1)       NOT NULL,
        ID_EMITENTE      INT           NULL,
        ID_CLIENTE       INT           NULL,
        NOME_PESSOA      VARCHAR(150)  NULL,
        DOC_PESSOA       VARCHAR(14)   NULL,
        DESCRICAO        VARCHAR(255)  NOT NULL,
        CATEGORIA        VARCHAR(60)   NULL,
        DATA_LANCAMENTO  DATE          NOT NULL,
        DATA_VENCIMENTO  DATE          NOT NULL,
        VALOR            DECIMAL(15,2) NOT NULL DEFAULT 0,
        DATA_PAGAMENTO   DATE          NULL,
        VALOR_PAGO       DECIMAL(15,2) NULL,
        STATUS           TINYINT       NOT NULL DEFAULT 0,
        ORIGEM           VARCHAR(20)   NOT NULL DEFAULT 'MANUAL',
        ID_NFSE          BIGINT        NULL,
        ID_RECEBIMENTO   BIGINT        NULL,
        ID_EXTERNO       VARCHAR(100)  NULL,
        COBRANCA_ID      VARCHAR(80)   NULL,
        LINK_PAGAMENTO   VARCHAR(500)  NULL,
        OBSERVACAO       VARCHAR(1000) NULL,
        CRIADO_EM        DATETIME      NOT NULL,
        ATUALIZADO_EM    DATETIME      NOT NULL,
        PRIMARY KEY (ID_CONTA),
        KEY ix_conta_tipo_venc (TIPO, DATA_VENCIMENTO),
        KEY ix_conta_status (STATUS),
        KEY ix_conta_nfse (ID_NFSE),
        KEY ix_conta_recebimento (ID_RECEBIMENTO),
        UNIQUE KEY uq_conta_externo (ID_EXTERNO),
        UNIQUE KEY uq_conta_cobranca (COBRANCA_ID)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Plano de contas em dois níveis: grupo (obrigatório na conta) e
    # subgrupo (opcional). TIPO do grupo: 'R' crédito, 'P' débito, 'A' ambos.
    """CREATE TABLE IF NOT EXISTS tb_grupo_conta (
        ID_GRUPO     INT          NOT NULL AUTO_INCREMENT,
        NOME         VARCHAR(60)  NOT NULL,
        TIPO         CHAR(1)      NOT NULL DEFAULT 'A',
        ATIVO        TINYINT      NOT NULL DEFAULT 1,
        CRIADO_EM    DATETIME     NOT NULL,
        PRIMARY KEY (ID_GRUPO),
        KEY ix_grupo_nome (NOME)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    """CREATE TABLE IF NOT EXISTS tb_subgrupo_conta (
        ID_SUBGRUPO  INT          NOT NULL AUTO_INCREMENT,
        ID_GRUPO     INT          NOT NULL,
        NOME         VARCHAR(60)  NOT NULL,
        ATIVO        TINYINT      NOT NULL DEFAULT 1,
        CRIADO_EM    DATETIME     NOT NULL,
        PRIMARY KEY (ID_SUBGRUPO),
        KEY ix_subgrupo_grupo (ID_GRUPO)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # ---------------------------------------------------------- API aberta (v1)
    # Credencial de integração (OAuth2 client credentials). O secret só é
    # mostrado na criação; aqui fica o hash. ESCOPOS separados por espaço.
    """CREATE TABLE IF NOT EXISTS tb_api_cliente (
        ID_API_CLIENTE  INT           NOT NULL AUTO_INCREMENT,
        NOME            VARCHAR(100)  NOT NULL,
        CLIENT_ID       VARCHAR(40)   NOT NULL,
        SECRET_HASH     VARCHAR(255)  NOT NULL,
        SECRET_FINAL    VARCHAR(8)    NULL,
        ESCOPOS         VARCHAR(500)  NOT NULL DEFAULT '',
        IPS_PERMITIDOS  VARCHAR(500)  NULL,
        ATIVO           TINYINT       NOT NULL DEFAULT 1,
        CRIADO_EM       DATETIME      NOT NULL,
        CRIADO_POR      INT           NULL,
        ATUALIZADO_EM   DATETIME      NULL,
        ULTIMO_USO_EM   DATETIME      NULL,
        ULTIMO_IP       VARCHAR(45)   NULL,
        PRIMARY KEY (ID_API_CLIENTE),
        UNIQUE KEY uq_api_client_id (CLIENT_ID)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Registro de cada requisição à API aberta (auditoria / suporte).
    """CREATE TABLE IF NOT EXISTS tb_api_log (
        ID_API_LOG      BIGINT        NOT NULL AUTO_INCREMENT,
        ID_API_CLIENTE  INT           NULL,
        DATA_HORA       DATETIME      NOT NULL,
        METODO          VARCHAR(8)    NOT NULL,
        ROTA            VARCHAR(255)  NOT NULL,
        STATUS_HTTP     SMALLINT      NOT NULL,
        DURACAO_MS      INT           NOT NULL DEFAULT 0,
        IP              VARCHAR(45)   NULL,
        ID_REQUISICAO   VARCHAR(40)   NULL,
        PRIMARY KEY (ID_API_LOG),
        KEY ix_api_log_cliente (ID_API_CLIENTE, DATA_HORA),
        KEY ix_api_log_data (DATA_HORA)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Idempotency-Key: repete a mesma resposta para a mesma chave (evita, por
    # exemplo, emitir a mesma nota duas vezes num reenvio por timeout).
    """CREATE TABLE IF NOT EXISTS tb_api_idempotencia (
        ID_API_CLIENTE  INT           NOT NULL,
        CHAVE           VARCHAR(100)  NOT NULL,
        ROTA            VARCHAR(255)  NOT NULL,
        HASH_CORPO      CHAR(64)      NOT NULL,
        STATUS_HTTP     SMALLINT      NULL,
        RESPOSTA        MEDIUMTEXT    NULL,
        CRIADO_EM       DATETIME      NOT NULL,
        PRIMARY KEY (ID_API_CLIENTE, CHAVE)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",

    # Emissão de NFS-e em lote (processada em segundo plano).
    """CREATE TABLE IF NOT EXISTS tb_api_lote (
        ID_LOTE         VARCHAR(40)   NOT NULL,
        ID_API_CLIENTE  INT           NOT NULL,
        STATUS          VARCHAR(20)   NOT NULL DEFAULT 'PENDENTE',
        QUANTIDADE      INT           NOT NULL DEFAULT 0,
        PROCESSADAS     INT           NOT NULL DEFAULT 0,
        AUTORIZADAS     INT           NOT NULL DEFAULT 0,
        FALHAS          INT           NOT NULL DEFAULT 0,
        ITENS           MEDIUMTEXT    NOT NULL,
        RESULTADOS      MEDIUMTEXT    NULL,
        CRIADO_EM       DATETIME      NOT NULL,
        INICIADO_EM     DATETIME      NULL,
        CONCLUIDO_EM    DATETIME      NULL,
        PRIMARY KEY (ID_LOTE),
        KEY ix_api_lote_cliente (ID_API_CLIENTE, CRIADO_EM)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]

# (tabela, coluna, definição SQL da coluna)
_COLUNAS_DINAMICAS: list = [
    # % aproximado total dos tributos do Simples (alíquota efetiva do DAS) -> pTotTribSN
    ("tb_emitente", "PERC_TRIB_SN", "DECIMAL(5,2) NOT NULL DEFAULT 0 AFTER ALIQUOTA_ISS"),
    # Vários emitentes: ativo/inativo, o padrão das telas e o certificado A1
    # de cada um (arquivo em certs/ + senha cifrada). Sem arquivo, vale o
    # certificado do .env (CERT_MODO/CERT_PFX_PATH).
    ("tb_emitente", "ATIVO", "TINYINT NOT NULL DEFAULT 1"),
    ("tb_emitente", "PADRAO", "TINYINT NOT NULL DEFAULT 0"),
    ("tb_emitente", "CERT_ARQUIVO", "VARCHAR(255) NULL"),
    ("tb_emitente", "CERT_SENHA", "VARCHAR(500) NULL"),
    ("tb_nfse", "ID_EMITENTE", "INT NULL AFTER ID_NFSE"),
    # Nota gerada pelo sistema (a partir de recebimento bancário ou de conta
    # a receber): só pode ser emitida depois que o usuário confirma o
    # emitente e a descrição dos serviços.
    ("tb_nfse", "CONFIRMAR_DADOS", "TINYINT NOT NULL DEFAULT 0"),
    ("tb_nfse", "EMITENTE_CONFIRMADO", "TINYINT NOT NULL DEFAULT 0"),
    ("tb_nfse", "DESCRICAO_CONFIRMADA", "TINYINT NOT NULL DEFAULT 0"),
    # De onde veio a entrada: CORA | INFINITEPAY
    ("tb_recebimento", "ORIGEM", "VARCHAR(20) NOT NULL DEFAULT 'CORA' AFTER ID_RECEBIMENTO"),
    # Grupo/subgrupo de contas (substituem o texto livre CATEGORIA)
    ("tb_conta", "ID_GRUPO", "INT NULL AFTER CATEGORIA"),
    ("tb_conta", "ID_SUBGRUPO", "INT NULL AFTER ID_GRUPO"),
    # Cobrança InfinitePay com "Emitir a NFS-e ao receber":
    # 0 não, 1 aguardando o pagamento, 2 emitindo, 3 emitida, 4 falhou.
    # DESCRICAO_NFSE = descrição dos serviços confirmada ao gerar a cobrança.
    ("tb_conta", "EMITIR_AO_RECEBER", "TINYINT NOT NULL DEFAULT 0 AFTER LINK_PAGAMENTO"),
    ("tb_conta", "DESCRICAO_NFSE", "VARCHAR(2000) NULL AFTER EMITIR_AO_RECEBER"),
    ("tb_conta", "NFSE_AUTO_MSG", "VARCHAR(500) NULL AFTER DESCRICAO_NFSE"),
    # Cobrança: de quem é (INFINITEPAY | CORA; vazio com COBRANCA_ID = InfinitePay,
    # das contas de antes desta coluna). No Cora: boleto + Pix e o token da
    # página pública de pagamento (/pagar/{token}).
    ("tb_conta", "COBRANCA_ORIGEM", "VARCHAR(20) NULL AFTER COBRANCA_ID"),
    ("tb_conta", "PAGAMENTO_TOKEN", "VARCHAR(40) NULL AFTER LINK_PAGAMENTO"),
    ("tb_conta", "BOLETO_URL", "VARCHAR(500) NULL AFTER PAGAMENTO_TOKEN"),
    ("tb_conta", "LINHA_DIGITAVEL", "VARCHAR(80) NULL AFTER BOLETO_URL"),
    ("tb_conta", "PIX_EMV", "VARCHAR(600) NULL AFTER LINHA_DIGITAVEL"),
    ("tb_conta", "COBRANCA_VENCIMENTO", "DATE NULL AFTER PIX_EMV"),
    # Último envio da cobrança por WhatsApp
    ("tb_conta", "WHATSAPP_ENVIADO_EM", "DATETIME NULL AFTER COBRANCA_VENCIMENTO"),
]

# Chaves estrangeiras (nome, tabela, definição). Antes de criar, as
# referências órfãs são limpas pelo SQL de `limpar`.
_CHAVES: list = [
    {
        "nome": "fk_conta_cliente",
        "tabela": "tb_conta",
        "ddl": "FOREIGN KEY (ID_CLIENTE) REFERENCES tb_cliente (ID_CLIENTE) "
               "ON DELETE RESTRICT ON UPDATE CASCADE",
        "limpar": "UPDATE tb_conta k LEFT JOIN tb_cliente c ON c.ID_CLIENTE = k.ID_CLIENTE "
                  "SET k.ID_CLIENTE = NULL WHERE k.ID_CLIENTE IS NOT NULL AND c.ID_CLIENTE IS NULL",
    },
]

# Emitente inicial — os dados de endereço são o "endereço padrão" informado
# para tomadores sem endereço conhecido.
_EMITENTE_INICIAL = {
    "CNPJ": "12345678000195",
    "RAZAO_SOCIAL": "EMPRESA EXEMPLO LTDA",
    "ENDERECO": "RUA EXEMPLO",
    "NUMERO_ENDERECO": "100",
    "BAIRRO": "CENTRO",
    "CEP": "01001000",
    "MUNICIPIO": "SAO PAULO",
    "COD_MUNICIPIO": "3550308",
    "UF": "SP",
    "TELEFONE": "11999999999",
    "EMAIL": "contato@exemplo.com",
    "OPCAO_SIMPLES": 3,  # ME/EPP optante do Simples Nacional
}


def _coluna_existe(tabela: str, coluna: str) -> bool:
    row = db.query_one(
        "SELECT 1 AS X FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (tabela, coluna),
    )
    return row is not None


def _dados_iniciais() -> None:
    from base.authentication import gerar_hash_senha
    from cfg.config import Config

    if db.query_one("SELECT 1 AS X FROM tb_usuario LIMIT 1") is None:
        db.execute(
            "INSERT INTO tb_usuario (LOGIN, SENHA, NOME_USUARIO, ATIVO) VALUES (%s, %s, %s, 1)",
            ("admin", gerar_hash_senha(Config.ADMIN_SENHA_INICIAL), "Administrador"),
        )
        print("[schema] usuário admin criado", file=sys.stderr)

    if db.query_one("SELECT 1 AS X FROM tb_emitente LIMIT 1") is None:
        campos = list(_EMITENTE_INICIAL)
        db.execute(
            f"INSERT INTO tb_emitente ({', '.join(campos)}) "
            f"VALUES ({', '.join(['%s'] * len(campos))})",
            tuple(_EMITENTE_INICIAL[c] for c in campos),
        )
        print("[schema] emitente inicial criado", file=sys.stderr)

    # Sempre há um emitente padrão (o mais antigo ativo, se nenhum marcado).
    if db.query_one("SELECT 1 AS X FROM tb_emitente WHERE PADRAO = 1 AND ATIVO = 1") is None:
        row = db.query_one(
            "SELECT ID_EMITENTE FROM tb_emitente ORDER BY ATIVO DESC, ID_EMITENTE LIMIT 1"
        )
        if row:
            db.execute("UPDATE tb_emitente SET PADRAO = (ID_EMITENTE = %s)", (row["ID_EMITENTE"],))

    # Notas de antes do multi-emitente pertencem ao emitente original.
    db.execute(
        "UPDATE tb_nfse SET ID_EMITENTE = (SELECT MIN(ID_EMITENTE) FROM tb_emitente) "
        "WHERE ID_EMITENTE IS NULL"
    )

    # Contas lançadas com o texto livre CATEGORIA: vira grupo de contas.
    from infra.repositories.grupoContaRepository import GrupoContaRepository

    grupos = GrupoContaRepository()
    for row in db.query_all(
        "SELECT DISTINCT TIPO, CATEGORIA FROM tb_conta "
        "WHERE ID_GRUPO IS NULL AND CATEGORIA IS NOT NULL AND CATEGORIA <> ''"
    ):
        id_grupo = grupos.obter_ou_criar(row["CATEGORIA"], row["TIPO"])
        db.execute(
            "UPDATE tb_conta SET ID_GRUPO = %s WHERE ID_GRUPO IS NULL AND TIPO = %s AND CATEGORIA = %s",
            (id_grupo, row["TIPO"], row["CATEGORIA"]),
        )


def garantir_colunas() -> None:
    """Falha de esquema não derruba o serviço: registra no stderr e segue."""
    for ddl in _TABELAS:
        try:
            db.execute(ddl)
        except Exception as erro:  # noqa: BLE001
            print(f"[schema] falha ao garantir tabela: {erro}", file=sys.stderr)

    for tabela, coluna, definicao in _COLUNAS_DINAMICAS:
        try:
            if _coluna_existe(tabela, coluna):
                continue
            db.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")
            print(f"[schema] coluna criada: {tabela}.{coluna}", file=sys.stderr)
        except Exception as erro:  # noqa: BLE001
            print(f"[schema] falha ao garantir {tabela}.{coluna}: {erro}", file=sys.stderr)

    for chave in _CHAVES:
        try:
            if db.query_one(
                "SELECT 1 AS X FROM information_schema.TABLE_CONSTRAINTS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND CONSTRAINT_NAME = %s",
                (chave["tabela"], chave["nome"]),
            ):
                continue
            db.execute(chave["limpar"])
            db.execute(f"ALTER TABLE {chave['tabela']} ADD CONSTRAINT {chave['nome']} {chave['ddl']}")
            print(f"[schema] chave criada: {chave['nome']}", file=sys.stderr)
        except Exception as erro:  # noqa: BLE001
            print(f"[schema] falha ao garantir {chave['nome']}: {erro}", file=sys.stderr)

    try:
        _dados_iniciais()
    except Exception as erro:  # noqa: BLE001
        print(f"[schema] falha nos dados iniciais: {erro}", file=sys.stderr)


def agora() -> datetime:
    return datetime.now().replace(microsecond=0)
