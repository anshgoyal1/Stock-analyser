# Deploying on Oracle Cloud Always Free

The analyzer is a stateful Python server: it keeps its price cache, paper trade log
and Dhan credentials in `data/stock_cache.db` and writes chart PNGs to `charts/`.
That rules out serverless platforms, whose filesystems are wiped between
invocations. An Always Free VM runs the app unchanged, with a real disk, for as
long as the account exists.

Always Free compute (December 2026): 2 Arm OCPUs / 12 GB RAM as one or two
`VM.Standard.A1.Flex` instances, or two `VM.Standard.E2.1.Micro` x86 instances
(1/8 OCPU, 1 GB each), plus 200 GB block storage and 10 TB egress a month.
A card is required for identity verification; the trial credit is not used by
Always Free resources.

## 1. Create the instance

Console → Compute → Instances → Create instance.

- **Image:** Ubuntu 24.04 (or Canonical Ubuntu 22.04). The Oracle Linux and Ubuntu
  images both work; the commands below assume Ubuntu.
- **Shape:** `VM.Standard.A1.Flex`, 2 OCPUs / 12 GB. Arm capacity is often
  unavailable ("out of host capacity") — retry later or in another availability
  domain, or fall back to `VM.Standard.E2.1.Micro`. `pandas`, `numpy`,
  `matplotlib` and `curl_cffi` all publish aarch64 wheels, so the Arm shape needs
  no building.
- **Boot volume:** 50 GB is plenty (block storage is capped at 200 GB total).
- Add your SSH public key. Note the public IP.

## 2. Firewall ports (skip if using Cloudflare Tunnel)

If you use **Cloudflare Tunnel** (recommended in Step 5A), you do **not** need to
open ports `80` or `443` — `cloudflared` connects outbound over HTTPS and
forwards traffic locally to `127.0.0.1:8000`. Keep only SSH (`22`) open.

If you use **Caddy** (Step 5B), two separate firewalls sit in front of the
instance and both must allow traffic. First, the VCN's security list: Networking
→ VCN → Security Lists → default → Add Ingress Rules for TCP `80` and `443` from
`0.0.0.0/0`.

Then on the box itself. Oracle's Ubuntu images ship an iptables ruleset that
rejects everything except SSH:

```bash
sudo apt update && sudo apt install -y iptables-persistent
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

Leave port `8000` closed: the service binds to `127.0.0.1` and only Caddy reaches it.

## 3. Install the app

```bash
sudo apt install -y python3-venv python3-pip git
sudo mkdir -p /opt/stock-analyser
sudo chown "$USER":"$USER" /opt/stock-analyser
git clone https://github.com/anshgoyal1/Stock-analyser.git /opt/stock-analyser
cd /opt/stock-analyser
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
mkdir -p data charts .cache
```

Smoke test before wiring the service — it should print the listening URL and
`Ctrl-C` should stop it cleanly:

```bash
.venv/bin/python web_app.py --host 127.0.0.1 --port 8000
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/   # from a 2nd shell: 200
```

## 4. Run it as a service

Edit `deploy/systemd/stock-analyzer.service` first: set `PUBLIC_HOSTS` to your real
hostname, set `WRITE_TOKEN` to a long random secret
(`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`), and check `User=`
/ the paths if you installed somewhere other than `/opt/stock-analyser` as `ubuntu`.
Drop the `WRITE_TOKEN` line entirely if the site should stay read-only — search,
charts and scans keep working, but nothing can be saved.

```bash
sudo cp deploy/systemd/stock-analyzer.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now stock-analyzer
systemctl status stock-analyzer --no-pager
journalctl -u stock-analyzer -n 30 --no-pager     # expect: "Writes also accepted for public host(s): ..."
```

## 5A. TLS with Cloudflare Tunnel (Recommended)

Use a Cloudflare Tunnel when you want HTTPS without opening ports `80`/`443` on
your Oracle VM or managing Caddy/TLS certificates.

### Option 1: Permanent Named Tunnel (if you have a domain on Cloudflare)

1. Install `cloudflared` on the Oracle Ubuntu VM:

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update && sudo apt-get install -y cloudflared
```

2. In the Cloudflare dashboard (**Zero Trust** → **Networks** → **Tunnels** →
   **Create a tunnel** → **Cloudflared**):
   - Name the tunnel (e.g. `stock-analyzer`).
   - Install the connector on the VM using the generated token command:
     ```bash
     sudo cloudflared service install <TUNNEL_TOKEN>
     ```
   - Add a **Published application route** (Public Hostname):
     - **Subdomain / Domain:** e.g. `stocks.yourdomain.com`
     - **Service:** `HTTP` → `http://127.0.0.1:8000`
3. Make sure `PUBLIC_HOSTS` in `/etc/systemd/system/stock-analyzer.service`
   matches that exact hostname (`stocks.yourdomain.com`), then run:
   `sudo systemctl daemon-reload && sudo systemctl restart stock-analyzer`.
4. (Optional) Put Cloudflare Access in front of `stocks.yourdomain.com` in
   **Zero Trust** → **Access** → **Applications**, or rely on `WRITE_TOKEN` for
   write protection.
5. Connect the GitHub Pages frontend (`https://anshgoyal1.github.io/Stock-analyser/`):
   - Either paste `https://stocks.yourdomain.com` (+ optional `WRITE_TOKEN`) into
     **Cache & History → Backend Server Connection**, or set
     `DEFAULT_PUBLIC_API_BASE = "https://stocks.yourdomain.com"` in `app.js` and
     push to GitHub.

### Option 2: Quick Tunnel (no domain required, temporary URL)

If you do not have a domain yet, you can test immediately with a temporary
`trycloudflare.com` URL:

```bash
# Install cloudflared first using the apt commands in Option 1, then run:
cloudflared tunnel --url http://127.0.0.1:8000
```

Or run it in the background with systemd:

```bash
sudo cp deploy/systemd/cloudflared-quick.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cloudflared-quick
journalctl -u cloudflared-quick -n 30 --no-pager   # copy the https://*.trycloudflare.com URL
```

Set `PUBLIC_HOSTS` to that printed `*.trycloudflare.com` hostname if you need
writes (Quick Tunnel URLs change whenever `cloudflared` restarts).

## 5B. TLS with Caddy (Alternative)

Point an A record for your hostname at the instance's public IP first, then:

```bash
sudo apt install -y caddy
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile          # set the hostname and the ACME email
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Caddy fetches the certificate on the first request. To put a password in front of
the app while the site is public, generate a hash and uncomment the `basic_auth`
block:

```bash
caddy hash-password --plaintext 'choose-a-password'
```

## 6. Verify

```bash
# Page and assets
curl -sS -o /dev/null -w '%{http_code}\n' https://trade.example.com/            # 200
# A write with the token is accepted (here the empty Dhan body fails validation)
curl -sS -X POST -H 'Content-Type: application/json' \
     -H 'Origin: https://trade.example.com' -H "X-Write-Token: $WRITE_TOKEN" \
     -d '{}' https://trade.example.com/api/dhan/config                        # 400
# The same write without the token: refused for a stranger holding the link
curl -sS -X POST -H 'Content-Type: application/json' \
     -H 'Origin: https://trade.example.com' -d '{}' \
     https://trade.example.com/api/dhan/config                                 # 401
# A write that must be refused: a Host the allowlist does not name
curl -sS -X POST -H 'Host: attacker.example.com' -H 'Content-Type: application/json' \
     -d '{}' https://trade.example.com/api/cache/clear                        # 403
# Foreign Origin is still refused even with a valid token
curl -sS -X POST -H 'Origin: https://evil.example.com' -H "X-Write-Token: $WRITE_TOKEN" \
     -H 'Content-Type: application/json' -d '{}' \
     https://trade.example.com/api/dhan/config                                 # 403
```

In a browser, unlock writes once per device (30 days) by opening
`https://trade.example.com/?write_token=<token>`; the redirect stores an HttpOnly
cookie and removes the token from the address bar. The token is a write-only
gate — reads stay public.

## Operational notes

- **Idle reclamation.** Oracle may stop an Always Free instance whose
  95th-percentile CPU, network and memory use all stay under 20% over 7 days. It
  emails first, and stops rather than deletes the instance, so
  `data/stock_cache.db` survives on the boot volume — start it again from the
  console. This app is idle most of the day, so budget for that.
- **Back up the database.** It holds the paper trade log and the Dhan token:
  `sudo cp /opt/stock-analyser/data/stock_cache.db ~/stock_cache-$(date +%F).db`,
  and copy it off the box.
- **No accounts.** The UI accepts Dhan broker credentials, so keep Cloudflare
  Access (or Caddy `basic_auth`) enabled, or restrict the hostname.
  `WRITE_TOKEN` stops strangers from *changing* anything, but reads (prices,
  charts, the paper-trade log) are still public.
- **Updating:** `cd /opt/stock-analyser && git pull && .venv/bin/pip install -r requirements.txt && sudo systemctl restart stock-analyzer`.
