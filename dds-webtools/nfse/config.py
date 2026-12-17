import os
from pydantic_settings import BaseSettings

class NfseSettings(BaseSettings):
    PROJECT_NAME: str = "Sistema Fiscal Multi-Empresas (NFS-e & Boletim Cidades)"
    API_PREFIX: str = "/api/nfse"
    
    # Fiscal Environment Isolation (homologacao | producao)
    NFSE_ENV: str = os.getenv("NFSE_ENV", "homologacao").lower()
    ALLOW_PRODUCTION_EMISSION: bool = os.getenv("ALLOW_PRODUCTION_EMISSION", "false").lower() == "true"
    TEST_ONLY_MODE: bool = os.getenv("TEST_ONLY_MODE", "true").lower() == "true"
    TEST_AUTH_CODE: str = os.getenv("TEST_AUTH_CODE", "")
    
    # Issuer Company (PUTON & DAL MOLIN LTDA)
    EMISSOR_CNPJ: str = "85482594000177"
    EMISSOR_RAZAO: str = "PUTON & DAL MOLIN LTDA"
    EMISSOR_IM: str = os.getenv("EMISSOR_IM", "")
    CERTIFICADO_PFX_PATH: str = os.getenv(
        "CERTIFICADO_PFX_PATH",
        "/secrets/nfse/certificado.pfx" if os.path.exists("/secrets/nfse/certificado.pfx") else "",
    )
    CERTIFICADO_PFX_PASSWORD: str = os.getenv("CERTIFICADO_PFX_PASSWORD", "")
    EMISSOR_UF: str = "PR"
    EMISSOR_MUNICIPIO_IBGE: str = "4118501"  # Pato Branco/PR IBGE
    EMISSOR_MUNICIPIO_NOME: str = "PATO BRANCO"
    
    # Active Provider (mock | pato_branco | sefin_nacional)
    DEFAULT_PROVIDER: str = os.getenv("DEFAULT_PROVIDER", "mock")
    PATO_BRANCO_TEST_API_BASE: str = os.getenv(
        "PATO_BRANCO_TEST_API_BASE",
        "https://reformatributaria.cidade360.cloud/nfse.api.teste/NotaNacional",
    )
    
    # Pato Branco / Cidade360 API Base URL
    PATO_BRANCO_API_BASE: str = os.getenv(
        "PATO_BRANCO_API_BASE",
        "https://webapp1-patobranco.cidade360.cloud/Nfse.Api/NotaNacional"
    )
    PATO_BRANCO_TEST_IBGE: str = "3542404"  # IBGE de teste conforme documentação municipal
    
    # Federal Sefin Nacional URLs
    SEFIN_NACIONAL_PROD_RESTRITA: str = "https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional"
    SEFIN_NACIONAL_PROD: str = "https://sefin.nfse.gov.br/SefinNacional"

nfse_settings = NfseSettings()
