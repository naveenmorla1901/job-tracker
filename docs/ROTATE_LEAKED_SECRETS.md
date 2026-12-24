# Rotate the leaked job-tracker secrets (runbook)

One-time steps for Naveen's Oracle server after PR 10. No secret values here; the fingerprint below is of the old public key.

Rotate the job-tracker server secrets that leaked in the public repo. Server only; nothing runs on the ProBook. Run exactly, in order; at a failed check, stop and report. Never print anything from a .env file, a password or a private key. Leaked key fingerprint: SHA256:PFl0xY4ECUbMT58l2jV/YAKqMGQsM+1zmsZTllQFOLI ("github-actions-deploy").

Every server step: paste the block into $s, then run
  $s -replace "`r","" | ssh -F C:\projects\oracle\ssh_config oracle "bash -s"

---- PART A: check (writes nothing) ----
A1 (PC): which local keys are the leaked one?
  Get-ChildItem $HOME\.ssh\*.pub, C:\projects\oracle\*.pub -ErrorAction SilentlyContinue | % { "$($_.FullName)  $(ssh-keygen -lf $_.FullName)" }
  Select-String -Path C:\projects\oracle\ssh_config -Pattern IdentityFile
Report: any file whose fingerprint matches, and the IdentityFile path(s).

A2 (server):
$s = @'
echo "== authorized_keys"; ssh-keygen -lf ~/.ssh/authorized_keys | nl
echo "== postgres listening"; sudo ss -ltnp | grep 5432
echo "== env files naming DATABASE_URL (names only)"; grep -l DATABASE_URL ~/job-tracker/.env ~/.job_tracker/* /etc/systemd/system/job-tracker* 2>/dev/null
echo "== services"; systemctl list-units 'job-tracker*' --all --no-legend | awk '{print $1, $3, $4}'
'@
Report: which authorized_keys line(s) match the leaked fingerprint, whether 5432 is on 127.0.0.1 only, the file names, the services. STOP here and report if a file other than ~/job-tracker/.env names DATABASE_URL.

---- PART B: new database password (server) ----
$s = @'
set -e
cd ~/job-tracker
cp .env .env.bak-rotate && chmod 600 .env .env.bak-rotate
DBUSER="$(grep '^DATABASE_URL=' .env | head -1 | sed -E 's#^DATABASE_URL=["'\'']?[a-z0-9+]+://([^:@/]+).*#\1#')"; DBUSER="${DBUSER:-postgres}"; echo "db user: $DBUSER"
NEWPW="$(openssl rand -hex 24)"
sudo -u postgres psql -qc "ALTER USER \"${DBUSER}\" WITH PASSWORD '${NEWPW}';"
NEWPW="$NEWPW" python3 - <<'PY'
import os, re
from urllib.parse import urlsplit, urlunsplit
p = os.path.expanduser("~/job-tracker/.env"); pw = os.environ["NEWPW"]
lines = open(p).read().splitlines(); done = False
for i, l in enumerate(lines):
    if l.startswith("DATABASE_URL="):
        u = urlsplit(l.split("=", 1)[1].strip().strip('"\''))
        host = u.hostname or "localhost"; port = f":{u.port}" if u.port else ""
        lines[i] = "DATABASE_URL=" + urlunsplit((u.scheme, f"{u.username or 'postgres'}:{pw}@{host}{port}", u.path, u.query, u.fragment)); done = True
if not done: lines.append(f"DATABASE_URL=postgresql://postgres:{pw}@localhost:5432/job_tracker")
open(p, "w").write("\n".join(lines) + "\n"); print("env updated")
PY
unset NEWPW
venv/bin/python -c "import app.config as c, sqlalchemy as s; s.create_engine(c.SQLALCHEMY_DATABASE_URL).connect().close(); print('db ok')"
for u in $(systemctl list-units 'job-tracker*' --all --no-legend | awk '{print $1}' | grep '\.service$'); do sudo systemctl restart "$u"; done
sleep 15; curl -fsS localhost:8000/health && echo; systemctl list-units 'job-tracker*' --no-legend | awk '{print $1, $3, $4}'
'@
Check: "env updated", "db ok", health answers, services active. If "db ok" fails: cp ~/job-tracker/.env.bak-rotate ~/job-tracker/.env is NOT a fix (password already changed); report instead.
On success: ssh ... oracle "shred -u ~/job-tracker/.env.bak-rotate"

---- PART C: new deploy key (PC, then GitHub, then server) ----
C1 (PC): ssh-keygen -t ed25519 -f $HOME\.ssh\job_tracker_deploy_key -C github-actions-deploy-2026-12   (press Enter twice for no passphrase)
C2 (PC): Get-Content $HOME\.ssh\job_tracker_deploy_key.pub | ssh -F C:\projects\oracle\ssh_config oracle "cat >> ~/.ssh/authorized_keys"
C3 (PC, only if `gh auth status` shows logged in): Get-Content $HOME\.ssh\job_tracker_deploy_key -Raw | gh secret set DEPLOYMENT_PRIVATE_KEY -R naveenmorla1901/job-tracker
   Otherwise Naveen does it: github.com/naveenmorla1901/job-tracker > Settings > Secrets and variables > Actions > DEPLOYMENT_PRIVATE_KEY > Update, paste the whole private key file.
C4: Naveen re-runs the latest "Deploy" run in the repo's Actions tab (or merges PR 10). Check: it passes.
C5: If A1 showed the IdentityFile is the leaked key, first change that IdentityFile line to $HOME\.ssh\job_tracker_deploy_key and test: ssh -F C:\projects\oracle\ssh_config oracle "echo ok". Then remove the leaked line(s) on the server:
$s = @'
set -e
cp ~/.ssh/authorized_keys ~/.ssh/authorized_keys.bak-rotate
python3 - <<'PY'
import base64, hashlib, os
p = os.path.expanduser("~/.ssh/authorized_keys"); bad = "PFl0xY4ECUbMT58l2jV/YAKqMGQsM+1zmsZTllQFOLI"; keep = []; n = 0
for l in open(p).read().splitlines():
    parts = l.split(); fp = None
    for x in parts:
        try: fp = base64.b64encode(hashlib.sha256(base64.b64decode(x, validate=True)).digest()).decode().rstrip("="); break
        except Exception: pass
    if fp == bad: n += 1; continue
    keep.append(l)
open(p, "w").write("\n".join(keep) + "\n"); print("removed", n)
PY
ssh-keygen -lf ~/.ssh/authorized_keys | nl
'@
Check from PC: ssh -F C:\projects\oracle\ssh_config oracle "echo still ok". If it fails, Naveen restores from the OCI console. Report "removed N".
