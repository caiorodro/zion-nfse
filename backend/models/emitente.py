from dataclasses import dataclass
from typing import Optional


@dataclass
class Emitente:
    ID_EMITENTE: int = 0                # 0 = novo
    CNPJ: str = ""
    RAZAO_SOCIAL: str = ""
    NOME_FANTASIA: Optional[str] = None
    INSCRICAO_MUNICIPAL: Optional[str] = None
    ENDERECO: Optional[str] = None
    NUMERO_ENDERECO: Optional[str] = None
    COMPLEMENTO: Optional[str] = None
    BAIRRO: Optional[str] = None
    CEP: Optional[str] = None
    MUNICIPIO: Optional[str] = None
    COD_MUNICIPIO: Optional[str] = None
    UF: Optional[str] = None
    EMAIL: Optional[str] = None
    TELEFONE: Optional[str] = None
    # Simples Nacional (opSimpNac): 1 não optante, 2 MEI, 3 ME/EPP
    OPCAO_SIMPLES: int = 1
    # Regime especial de tributação (regEspTrib): 0 nenhum
    REGIME_ESPECIAL: int = 0
    # 1 produção, 2 produção restrita (homologação)
    AMBIENTE_NFSE: int = 2
    SERIE_DPS: str = "1"
    ULTIMO_NUMERO_DPS: int = 0
    # Padrões do serviço prestado (pré-preenchem a nota)
    COD_TRIB_NACIONAL: Optional[str] = None
    COD_TRIB_MUNICIPAL: Optional[str] = None
    COD_NBS: Optional[str] = None
    ALIQUOTA_ISS: float = 0.0
    # % total aproximado dos tributos do Simples (alíquota efetiva) -> pTotTribSN
    PERC_TRIB_SN: float = 0.0
    DESCRICAO_SERVICO: Optional[str] = None
    ATIVO: int = 1
    # O padrão abre selecionado nas notas novas e empresta o endereço para
    # clientes cadastrados sem endereço.
    PADRAO: int = 0


@dataclass
class CertificadoUpload:
    ARQUIVO_B64: str = ""   # conteúdo do .pfx em base64
    SENHA: str = ""
