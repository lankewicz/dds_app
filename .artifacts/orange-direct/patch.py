from pathlib import Path
path = Path('/app/main.py')
source = path.read_text()
old = '    return JSONResponse({"url": endpoint, "company": company, "expiresIn": 600,'
new = '    from monitor_read_access import backup_urls\n    return JSONResponse({"url": endpoint, "company": company, "expiresIn": 600, "backup": backup_urls(company),'
assert source.count(old) == 1
source = source.replace(old, new)
compile(source, str(path), 'exec')
path.write_text(source)
