from pathlib import Path
path = Path('/app/main.py')
source = path.read_text()
assert '@app.get("/api/torre/access")' not in source
assert 'request.state.portal_user' in source
source += '''

@app.get("/api/torre/access")
async def orange_read_access(request: Request):
    from torre_access import issue_token
    from urllib.parse import urlsplit
    user = getattr(request.state, "portal_user", None)
    if not user:
        return JSONResponse({"ok": False}, status_code=401, headers={"Cache-Control": "no-store"})
    if not has_permission(user, "monitor"):
        return JSONResponse({"ok": False}, status_code=403, headers={"Cache-Control": "no-store"})
    endpoint = os.environ.get("TORRE_PUBLIC_URL", "").rstrip("/")
    parsed = urlsplit(endpoint)
    key = os.environ.get("TORRE_SIGNING_KEY", "")
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ("", "/") or len(key.encode()) < 32):
        return JSONResponse({"ok": False, "message": "Orange ainda não configurado."}, status_code=503,
                            headers={"Cache-Control": "no-store"})
    company = os.environ.get("DDS_EMPRESA_PADRAO", "ChicoEletro")
    return JSONResponse({"url": endpoint, "company": company, "expiresIn": 600,
                         "token": issue_token(key, company, user["email"])},
                        headers={"Cache-Control": "no-store"})
'''
compile(source, str(path), 'exec')
path.write_text(source)
