from dataclasses import dataclass
from typing import Optional


@dataclass
class Cliente:
    ID_CLIENTE: int = 0
    RAZAO_SOCIAL: str = ""
    NOME_FANTASIA: Optional[str] = None
    CNPJ: Optional[str] = None          # CNPJ (14) ou CPF (11), só dígitos
    ENDERECO: Optional[str] = None
    NUMERO_ENDERECO: Optional[str] = None
    COMPLEMENTO: Optional[str] = None
    BAIRRO: Optional[str] = None
    CEP: Optional[str] = None
    MUNICIPIO: Optional[str] = None
    COD_MUNICIPIO: Optional[str] = None  # IBGE (7) — obrigatório na NFS-e
    UF: Optional[str] = None
    EMAIL: Optional[str] = None
    TELEFONE: Optional[str] = None
    ORIGEM: str = "MANUAL"               # MANUAL | CORA


@dataclass
class ClienteDoRecebimento:
    """Cadastro rápido do pagador de um recebimento bancário."""
    CNPJ: Optional[str] = None
    RAZAO_SOCIAL: Optional[str] = None
    EMAIL: Optional[str] = None
    TELEFONE: Optional[str] = None


@dataclass
class ListaCliente:
    ID_CLIENTE: int
    RAZAO_SOCIAL: str
    NOME_FANTASIA: Optional[str]
    CNPJ: Optional[str]
    MUNICIPIO: Optional[str]
    UF: Optional[str]
    ORIGEM: str
