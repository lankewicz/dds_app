"""Registra o Fiscal na aplicação DDS e no controle de acesso do portal."""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles


def install(app):
    if getattr(app.state, "fiscal_installed", False):
        return
    os.environ.setdefault("FISCAL_FIRESTORE_PROJECT", "fiscal-app-ae0ce")
    os.environ.setdefault("GCS_BUCKET_NAME", "fiscal-app-ae0ce-dados")
    import portal_auth

    portal_auth.PORTAL_AREAS["fiscal"] = "Fiscal / Boletim Cidades"
    paths = ("/boletim-cidades", "/api/nfse", "/api/empresas", "/vendor")
    portal_auth._PATH_PERMISSIONS = tuple((path, "fiscal") for path in paths) + tuple(
        entry for entry in portal_auth._PATH_PERMISSIONS if entry[0] not in paths
    )
    from boletim_cidades.routes.cidades_routes import router as cidades_router
    from nfse.routes import router as nfse_router

    app.include_router(cidades_router)
    app.include_router(nfse_router)
    app.mount("/vendor", StaticFiles(directory=str(Path(__file__).parent / "public" / "vendor")), name="fiscal_vendor")
    app.state.fiscal_installed = True
