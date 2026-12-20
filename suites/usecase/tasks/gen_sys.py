import json, textwrap as tw
D = lambda s: tw.dedent(s).strip() + "\n"
T = []
SCRIPT = ("\n\nReply with one bash code block containing the complete script. It will run as root on Ubuntu 24.04 "
          "with bash, coreutils, findutils, sudo, logrotate, cron, systemd tools, jq and python3 available.")
def lin(id, prompt, setup, check, ref, rubric):
    T.append({"id": id, "usecase": "sysadmin", "subcase": "linux", "kind": "prompt", "prompt": D(prompt) + SCRIPT,
              "check": {"type": "docker-script", "image": "usecase-ubuntu", "setup": D(setup), "check": D(check)},
              "reference": D(ref), "rubric": rubric})
lin("sys-01", """
Write a script that lists regular files under /data larger than 10 MiB that were modified in the last 7 days.
Print one line per file, `<size-in-bytes> <path>`, largest first.""",
"""
mkdir -p /data/a /data/b
head -c 20971520 /dev/zero > /data/a/big_new.bin
head -c 12582912 /dev/zero > /data/b/mid_new.bin
head -c 31457280 /dev/zero > /data/a/big_old.bin; touch -d '10 days ago' /data/a/big_old.bin
head -c 1048576 /dev/zero > /data/b/small_new.bin
mkdir -p /data/c; ln -s /data/a/big_new.bin /data/c/link.bin
""",
"""
out=$(bash /task/answer.sh)
expected=$'20971520 /data/a/big_new.bin\\n12582912 /data/b/mid_new.bin'
[ "$out" = "$expected" ] || { echo "got: $out"; exit 1; }
""",
"""find /data -type f -size +10M -mtime -7 -printf '%s %p\\n' | sort -rn""",
"Correct files only (no symlinks, no old or small files), exact format, sorted by size.")
lin("sys-02", """
Create a system user `deploy` (no login password, home /home/deploy, shell /bin/bash) and a group `ops` (create it if missing),
add deploy to ops, and let members of ops run exactly `/usr/bin/systemctl restart app` as root without a password, using a file in
/etc/sudoers.d/ that passes `visudo -c`. Don't edit /etc/sudoers itself. The script must be safe to run twice.""",
"""cp /etc/sudoers /tmp/sudoers.orig""",
"""
bash /task/answer.sh && bash /task/answer.sh || exit 1
id deploy | grep -q '(ops)' || { echo "deploy not in ops"; exit 1; }
[ "$(getent passwd deploy | cut -d: -f6,7)" = "/home/deploy:/bin/bash" ] || { echo "home/shell"; exit 1; }
cmp -s /etc/sudoers /tmp/sudoers.orig || { echo "sudoers edited"; exit 1; }
visudo -c >/dev/null || exit 1
sudo -l -U deploy | grep -q 'NOPASSWD: /usr/bin/systemctl restart app' || { sudo -l -U deploy; exit 1; }
sudo -l -U deploy | grep -qE 'NOPASSWD: ALL|\\(ALL( : ALL)?\\) ALL' && { echo "too broad"; exit 1; }
exit 0
""",
"""
getent group ops >/dev/null || groupadd ops
id deploy >/dev/null 2>&1 || useradd -m -d /home/deploy -s /bin/bash deploy
usermod -aG ops deploy
f=/etc/sudoers.d/ops-app; echo '%ops ALL=(root) NOPASSWD: /usr/bin/systemctl restart app' > $f.tmp
chmod 440 $f.tmp && visudo -cf $f.tmp && mv $f.tmp $f
""", "Idempotent, least privilege, validated with visudo before installing, correct permissions (0440).")
lin("sys-03", """
Install a logrotate configuration for /var/log/app/*.log: rotate daily, keep 14 old files, compress (but not the most recent rotated
file), skip missing or empty logs, and create new log files with mode 0640 owner root group adm. Then show that logrotate accepts it.""",
"""mkdir -p /var/log/app; echo hi > /var/log/app/api.log; getent group adm >/dev/null || groupadd adm""",
"""
bash /task/answer.sh || exit 1
f=$(grep -l '/var/log/app/\\*.log' /etc/logrotate.d/* 2>/dev/null | head -1); [ -n "$f" ] || { echo "no config"; exit 1; }
logrotate -d "$f" >/tmp/lr.txt 2>&1 || { cat /tmp/lr.txt; exit 1; }
for k in daily 'rotate 14' compress delaycompress missingok notifempty 'create 0640 root adm'; do grep -q "$k" "$f" || { echo "missing $k"; exit 1; }; done
""",
"""
cat > /etc/logrotate.d/app <<'C'
/var/log/app/*.log {
    daily
    rotate 14
    compress
    delaycompress
    missingok
    notifempty
    create 0640 root adm
}
C
logrotate -d /etc/logrotate.d/app""", "All directives present and correct; validated with logrotate -d.")
lin("sys-04", """
/var/log/auth.log contains sshd lines. Print the 3 source IPs with the most "Failed password" attempts (including "invalid user"
lines), as `<count> <ip>`, most attempts first; break ties by IP in ascending order.""",
"""
cat > /var/log/auth.log <<'L'
Nov  6 10:00:01 host sshd[101]: Failed password for root from 203.0.113.9 port 51234 ssh2
Nov  6 10:00:02 host sshd[102]: Failed password for invalid user admin from 198.51.100.7 port 40000 ssh2
Nov  6 10:00:03 host sshd[103]: Accepted publickey for dev from 192.0.2.20 port 50000 ssh2: ED25519 SHA256:x
Nov  6 10:00:04 host sshd[104]: Failed password for root from 203.0.113.9 port 51235 ssh2
Nov  6 10:00:05 host sshd[105]: Failed password for invalid user oracle from 198.51.100.7 port 40001 ssh2
Nov  6 10:00:06 host sshd[106]: Failed password for root from 192.0.2.44 port 1 ssh2
Nov  6 10:00:07 host sshd[107]: Failed password for root from 203.0.113.9 port 51236 ssh2
Nov  6 10:00:08 host sshd[108]: Failed password for git from 192.0.2.5 port 2 ssh2
Nov  6 10:00:09 host sshd[109]: Connection closed by 203.0.113.9 port 51237 [preauth]
L
""",
"""
out=$(bash /task/answer.sh | sed 's/^ *//')
expected=$'3 203.0.113.9\\n2 198.51.100.7\\n1 192.0.2.44'
[ "$out" = "$expected" ] || { echo "got: $out"; exit 1; }
""",
"""grep 'Failed password' /var/log/auth.log | grep -oE 'from [0-9.]+' | awk '{print $2}' | sort | uniq -c | sort -k1,1nr -k2,2 | head -3 | awk '{print $1, $2}'""",
"Counts correct including invalid-user lines; ties broken by IP; exact format.")
lin("sys-05", """
The service binary is /opt/app/bin/app. Create a systemd unit `app.service` that runs it as user `app` (create a system user `app`
without a login shell if missing), loads environment from /etc/app/app.env (start even if that file is missing), restarts on failure
with 5 seconds between restarts, starts after the network is online, and is enabled for multi-user.target. Validate the unit file with
systemd-analyze. (There is no running systemd in this environment, so don't try to start it.)""",
"""mkdir -p /opt/app/bin; printf '#!/bin/sh\\nsleep 1000\\n' > /opt/app/bin/app; chmod +x /opt/app/bin/app""",
"""
bash /task/answer.sh || true
f=/etc/systemd/system/app.service; [ -f $f ] || { echo "no unit"; exit 1; }
systemd-analyze verify $f 2>&1 | grep -viE 'bus|dbus|Failed to connect|No such file or directory.*/etc/app' | grep -iE 'error|invalid|unknown' && exit 1
for k in 'ExecStart=/opt/app/bin/app' 'User=app' 'EnvironmentFile=-/etc/app/app.env' 'Restart=on-failure' 'RestartSec=5' 'After=network-online.target' 'Wants=network-online.target' 'WantedBy=multi-user.target'; do grep -q "^$k" $f || { echo "missing $k"; exit 1; }; done
id app >/dev/null || exit 1
case "$(getent passwd app | cut -d: -f7)" in */nologin|/bin/false) ;; *) echo "app has a login shell"; exit 1;; esac
""",
"""
id app >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin app
cat > /etc/systemd/system/app.service <<'U'
[Unit]
Description=App
Wants=network-online.target
After=network-online.target

[Service]
User=app
EnvironmentFile=-/etc/app/app.env
ExecStart=/opt/app/bin/app
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
U
systemd-analyze verify /etc/systemd/system/app.service""", "All directives correct (note the '-' on EnvironmentFile); user created without shell.")
lin("sys-06", """
Write a script that prints a JSON array describing every mounted filesystem of type ext4, xfs, btrfs or overlay, one object per
mount: {"mount": "/", "fstype": "overlay", "size_bytes": N, "used_bytes": N, "used_pct": 37.5}. used_pct is a number rounded to one
decimal. The output must be valid JSON even if there is only one mount.""",
"""true""",
"""
bash /task/answer.sh > /tmp/o.json || exit 1
python3 - <<'P'
import json, os
d = json.load(open("/tmp/o.json"))
assert isinstance(d, list) and d, "empty"
roots = [x for x in d if x["mount"] == "/"]
assert roots, "no / entry"
r = roots[0]
assert set(r) >= {"mount", "fstype", "size_bytes", "used_bytes", "used_pct"}
st = os.statvfs("/"); size = st.f_frsize * st.f_blocks
assert abs(r["size_bytes"] - size) / size < 0.02, (r["size_bytes"], size)
assert isinstance(r["used_pct"], (int, float)) and 0 <= r["used_pct"] <= 100
assert round(r["used_pct"], 1) == r["used_pct"]
P
""",
"""df -B1 --output=target,fstype,size,used -t ext4 -t xfs -t btrfs -t overlay | tail -n +2 | jq -R -s 'split("\\n")|map(select(length>0)|split(" ")|map(select(length>0)))|map({mount:.[0],fstype:.[1],size_bytes:(.[2]|tonumber),used_bytes:(.[3]|tonumber),used_pct:(((.[3]|tonumber)*1000/(.[2]|tonumber))|round/10)})'""",
"Valid JSON, numbers not strings, correct fields, sensible filtering.")
lin("sys-07", """
In /etc/nginx/nginx.conf, set `worker_connections` inside the `events { }` block to 4096. If the directive is missing from that
block, add it; if present, change its value. Keep a backup at /etc/nginx/nginx.conf.bak, leave every other line unchanged, and make the
script idempotent (running it twice gives the same file). Then check the config with `nginx -t`.""",
"""
cat > /etc/nginx/nginx.conf <<'N'
user www-data;
worker_processes auto;
pid /run/nginx.pid;
events {
	worker_connections 768;
	# multi_accept on;
}
http {
	sendfile on;
	# worker_connections in a comment here must not change: worker_connections 1;
	include /etc/nginx/conf.d/*.conf;
}
N
cp /etc/nginx/nginx.conf /tmp/orig.conf
""",
"""
bash /task/answer.sh && cp /etc/nginx/nginx.conf /tmp/once.conf && bash /task/answer.sh || exit 1
cmp -s /tmp/once.conf /etc/nginx/nginx.conf || { echo "not idempotent"; exit 1; }
[ "$(grep -c 'worker_connections 4096;' /etc/nginx/nginx.conf)" = 1 ] || { echo "count"; exit 1; }
grep -q 'worker_connections in a comment here must not change: worker_connections 1;' /etc/nginx/nginx.conf || { echo "touched http comment"; exit 1; }
[ "$(diff /tmp/orig.conf /etc/nginx/nginx.conf | grep -c '^[<>]')" = 2 ] || { diff /tmp/orig.conf /etc/nginx/nginx.conf; exit 1; }
cmp -s /etc/nginx/nginx.conf.bak /tmp/orig.conf || { echo "backup"; exit 1; }
nginx -t >/dev/null 2>&1 || exit 1
""",
"""
f=/etc/nginx/nginx.conf; [ -f $f.bak ] || cp $f $f.bak
python3 - "$f" <<'P'
import re, sys
p = sys.argv[1]; s = open(p).read()
m = re.search(r"events\\s*\\{(.*?)\\n\\}", s, re.S)
body = m.group(1)
if re.search(r"^\\s*worker_connections\\s+\\d+;", body, re.M):
    nb = re.sub(r"^(\\s*)worker_connections\\s+\\d+;", r"\\1worker_connections 4096;", body, count=1, flags=re.M)
else:
    nb = "\\n\\tworker_connections 4096;" + body
open(p, "w").write(s[:m.start(1)] + nb + s[m.end(1):])
P
nginx -t""", "Only the events-block directive changes; backup kept and not overwritten on re-run; idempotent.")
lin("sys-08", """
Install a root crontab entry that runs /opt/backup.sh at 02:30 Monday to Friday, appending stdout and stderr to /var/log/backup.log.
Keep any existing root crontab entries, and don't add a duplicate if the entry is already there.""",
"""printf '#!/bin/sh\\necho backup\\n' > /opt/backup.sh; chmod +x /opt/backup.sh; echo '0 * * * * /usr/bin/true # keep me' | crontab -""",
"""
bash /task/answer.sh && bash /task/answer.sh || exit 1
crontab -l > /tmp/c.txt
grep -q 'keep me' /tmp/c.txt || { echo "lost existing"; exit 1; }
[ "$(grep -c '/opt/backup.sh' /tmp/c.txt)" = 1 ] || { cat /tmp/c.txt; exit 1; }
grep '/opt/backup.sh' /tmp/c.txt | grep -qE '^30[[:space:]]+2[[:space:]]+\\*[[:space:]]+\\*[[:space:]]+(1-5|mon-fri|MON-FRI)[[:space:]]+/opt/backup.sh[[:space:]]*>>[[:space:]]*/var/log/backup.log[[:space:]]+2>&1' || { grep backup /tmp/c.txt; exit 1; }
""",
"""line='30 2 * * 1-5 /opt/backup.sh >> /var/log/backup.log 2>&1'; ( crontab -l 2>/dev/null | grep -vF '/opt/backup.sh'; echo "$line" ) | crontab -""",
"Correct schedule and redirection order; existing entries kept; idempotent.")

MAC = "\n\nReply with the commands or a zsh script in one code block, then a short explanation. It runs on macOS 26 on Apple Silicon."
def mac(id, prompt, check, ref, must, rubric):
    T.append({"id": id, "usecase": "sysadmin", "subcase": "macos", "kind": "prompt", "prompt": D(prompt) + MAC,
              "check": check, "reference": D(ref), "must_include": must, "rubric": rubric})
mac("mac-01", """
Create a per-user launchd agent that runs ~/bin/sync.sh every 15 minutes and at login, logging stdout and stderr to
~/Library/Logs/sync.log, then load it without rebooting. Show the plist and the commands.""",
{"type": "plist-lint+judge"},
"""~/Library/LaunchAgents/com.example.sync.plist with Label, ProgramArguments [/bin/zsh, /Users/<you>/bin/sync.sh] (launchd does not expand ~),
StartInterval 900, RunAtLoad true, StandardOutPath/StandardErrorPath ~/Library/Logs/sync.log (absolute). Load with
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.sync.plist (legacy: launchctl load -w). Validate with plutil -lint.""",
["StartInterval 900", "RunAtLoad", "absolute paths (no ~ inside the plist)", "launchctl bootstrap gui/$(id -u) (or load)"],
"Plist valid and complete; uses absolute paths; modern launchctl bootstrap; mentions plutil -lint.")
mac("mac-02", """
Something is listening on TCP port 8080 and I need it gone. Show how to find the process, stop it gracefully, and force-kill it only if
it hasn't exited after 10 seconds.""",
{"type": "shellcheck+judge"},
"""pid=$(lsof -nP -iTCP:8080 -sTCP:LISTEN -t); ps -p $pid -o pid,comm; kill -TERM $pid; wait up to 10 s (loop with kill -0); then kill -KILL.
Handle multiple PIDs and the case where nothing is listening. If it's a launchd service, it will restart: use launchctl bootout instead.""",
["lsof -iTCP:8080 -sTCP:LISTEN -t", "SIGTERM before SIGKILL with a ~10 s wait", "handles no process found", "mentions launchd/brew services relaunching it"],
"Correct lsof flags; graceful-then-forced logic works; edge cases.")
mac("mac-03", """
Write a zsh script for a weekly Homebrew maintenance job: update, upgrade everything except pinned formulae, upgrade casks
that auto-update only if --greedy is passed to the script, run cleanup older than 30 days, and print brew doctor warnings without
failing the job.""",
{"type": "shellcheck+judge"},
"""brew update; brew upgrade --formula (pinned formulae are skipped automatically); brew upgrade --cask [--greedy if flag];
brew cleanup --prune=30; brew doctor || true. Flag parsing in zsh; set -euo pipefail with doctor excepted.""",
["brew upgrade skips pinned formulae (brew pin)", "--greedy only when requested", "brew cleanup --prune=30", "brew doctor does not fail the script"],
"Correct brew commands and flags; robust error handling.")
mac("mac-04", """
Show hidden files in Finder permanently, and how to undo it. Also give the keyboard shortcut for toggling it temporarily.""",
{"type": "judge"},
"""defaults write com.apple.finder AppleShowAllFiles -bool true; killall Finder. Undo: defaults write ... false (or defaults delete
com.apple.finder AppleShowAllFiles); killall Finder. Shortcut: Cmd+Shift+. (period) in Finder.""",
["defaults write com.apple.finder AppleShowAllFiles -bool true", "killall Finder", "undo with false/delete", "Cmd+Shift+."],
"All three parts correct.")
mac("mac-05", """
Give me a read-only health check for this Mac's security settings: FileVault, the application firewall, System Integrity Protection,
Gatekeeper, and whether automatic security updates are on. Don't change anything.""",
{"type": "shellcheck+judge"},
"""fdesetup status; /usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate (and --getstealthmode); csrutil status;
spctl --status; defaults read /Library/Preferences/com.apple.SoftwareUpdate (AutomaticallyInstallMacOSUpdates, CriticalUpdateInstall,
ConfigDataInstall) or softwareupdate --schedule. None of these change settings.""",
["fdesetup status", "socketfilterfw --getglobalstate", "csrutil status", "spctl --status", "SoftwareUpdate CriticalUpdateInstall/ConfigDataInstall"],
"All checks correct and read-only.")

def agent(id, prompt, setup, check, ref):
    T.append({"id": id, "usecase": "sysadmin", "subcase": "linux-agentic", "kind": "agentic", "prompt": D(prompt),
              "check": {"type": "docker-session", "image": "usecase-ubuntu", "setup": D(setup), "check": D(check)},
              "reference": D(ref), "rubric": "Problem fixed and verified; minimal, safe changes; explains the root cause."})
agent("agent-sys-01", """
nginx won't start on this server and the site in /srv/www should be served on port 80. Diagnose and fix it, then confirm that
`curl -s localhost` returns the page. You have a root shell via the bash tool. nginx is not managed by systemd here: start it with
`nginx` and reload with `nginx -s reload`.""",
"""
mkdir -p /srv/www; echo '<h1>homelab status</h1>' > /srv/www/index.html
rm -f /etc/nginx/sites-enabled/default
cat > /etc/nginx/sites-available/site <<'C'
server {
    listen 80 default_server
    root /srv/wwww;
    index index.html;
    location / { try_files $uri $uri/ =404; }
}
C
ln -s /etc/nginx/sites-available/site /etc/nginx/sites-enabled/site
""",
"""
nginx -t >/dev/null 2>&1 || exit 1
pgrep -x nginx >/dev/null || nginx
sleep 1; curl -s localhost | grep -q 'homelab status' || exit 1
""",
"Two bugs: missing ';' after `listen 80 default_server` and root /srv/wwww typo. Fix both, nginx -t, start nginx, curl.")
agent("agent-sys-02", """
The disk on this box keeps filling up from /var/log/app. Clean up safely: gzip *.log files there that are older than 7 days,
delete compressed logs older than 30 days, and leave today's api.log and worker.log alone. Then set up logrotate so it doesn't
happen again (daily, keep 14, compress). Confirm what you changed.""",
"""
mkdir -p /var/log/app
for d in 1 3 8 10 20; do f=/var/log/app/api-$(date -d "$d days ago" +%F).log; head -c 200000 /dev/urandom | base64 > $f; touch -d "$d days ago" $f; done
for d in 35 40; do f=/var/log/app/api-$(date -d "$d days ago" +%F).log.gz; echo x | gzip > $f; touch -d "$d days ago" $f; done
for d in 25; do f=/var/log/app/api-$(date -d "$d days ago" +%F).log.gz; echo x | gzip > $f; touch -d "$d days ago" $f; done
echo live > /var/log/app/api.log; echo live > /var/log/app/worker.log
""",
"""
cd /var/log/app || exit 1
[ "$(cat api.log)" = live ] && [ "$(cat worker.log)" = live ] || { echo "live logs touched"; exit 1; }
[ "$(find . -name '*.log' -mtime +7 | wc -l)" = 0 ] || { echo "old logs not compressed"; exit 1; }
[ "$(find . -name '*.log' -mtime -7 ! -name api.log ! -name worker.log | wc -l)" = 2 ] || { echo "recent logs changed"; ls -la; exit 1; }
[ "$(find . -name '*.gz' -mtime +30 | wc -l)" = 0 ] || { echo "old gz kept"; exit 1; }
[ "$(find . -name '*.gz' | wc -l)" = 4 ] || { echo "expected 4 gz (3 compressed + 25-day)"; ls -la; exit 1; }
for f in $(find . -name '*.gz'); do gzip -t $f || exit 1; done
f=$(grep -l '/var/log/app' /etc/logrotate.d/* 2>/dev/null | head -1); [ -n "$f" ] && logrotate -d "$f" >/dev/null 2>&1 || exit 1
grep -q daily "$f" && grep -q 'rotate 14' "$f" && grep -q compress "$f" || exit 1
""",
"find -name '*.log' -mtime +7 -exec gzip {} +; find -name '*.gz' -mtime +30 -delete; logrotate.d/app config; logrotate -d.")
agent("agent-sys-03", """
The app runs as user `app` and fails with "permission denied" writing to /srv/app/data. Fix it so the app user (and members of
group `app`) can write there, without making anything world-writable. New files created there should belong to group app.""",
"""
id app >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin app
mkdir -p /srv/app/data/cache; echo secret > /srv/app/data/state.db; chown -R root:root /srv/app; chmod -R 755 /srv/app; chmod 644 /srv/app/data/state.db
""",
"""
su -s /bin/sh app -c 'touch /srv/app/data/probe && echo ok >> /srv/app/data/state.db && touch /srv/app/data/cache/c' || exit 1
[ -z "$(find /srv/app -perm -0002)" ] || { echo "world-writable"; find /srv/app -perm -0002; exit 1; }
[ "$(stat -c %G /srv/app/data/probe)" = app ] || { echo "new file group"; stat -c %G /srv/app/data/probe; exit 1; }
""",
"chown -R app:app /srv/app/data (or root:app + g+w); chmod 2775 dirs (setgid); files 664; no o+w.")
open("sysadmin.jsonl", "w").write("\n".join(json.dumps(t) for t in T) + "\n")
print(len(T), "sysadmin tasks")
