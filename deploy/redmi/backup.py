import hashlib, http.client, json, os, subprocess, tempfile, time
from pathlib import Path
os.umask(0o077)
root=Path.home()/".config/mi"
state=root/"latest.json"
def upload():
    with tempfile.TemporaryFile() as dump:
        subprocess.run(["pg_dump","-Fc","mi_attendance"],stdout=dump,check=True,timeout=600)
        size=dump.tell()
        dump.seek(0)
        subprocess.run(["pg_restore","-f","-"],stdin=dump,stdout=subprocess.DEVNULL,check=True,timeout=600)
        dump.seek(0)
        digest=hashlib.file_digest(dump,"sha256").hexdigest()
        dump.seek(0)
        conn=http.client.HTTPSConnection("mi-redmi-backup.pranjalnikhare2003.workers.dev",timeout=150)
        conn.request("PUT","/mi_attendance",dump,{"Authorization":"Bearer "+(root/"upload-key").read_text().strip(),"X-Sha256":digest,"Content-Length":str(size)})
        resp=conn.getresponse()
        if resp.status!=200: raise RuntimeError("HTTP "+str(resp.status))
        receipt=json.load(resp)
        if receipt["sha256"]!=digest or receipt["size"]!=size: raise RuntimeError("checksum mismatch")
        receipt["time"]=time.time()
        tmp=state.with_suffix(".tmp")
        tmp.write_text(json.dumps(receipt))
        tmp.replace(state)
while True:
    try:
        delay=json.loads(state.read_text())["time"]+604800-time.time() if state.exists() else 0
        if delay>0:
            time.sleep(min(delay,900))
            continue
        upload()
        (root/"last-error").unlink(missing_ok=True)
    except Exception as e:
        (root/"last-error").write_text(time.ctime()+" "+str(e))
        time.sleep(900)
