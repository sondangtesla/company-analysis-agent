# Public deployment

The system runs on one server with the same Docker services as a local run, plus Caddy as the only public entry point. The database is Neon, so the server holds no business data apart from n8n's own store.

| Address | Serves | Protected by |
|---|---|---|
| `https://<DOMAIN_NAME>` | Dashboard; the API under `/api` | One shared password (HTTP Basic Auth) |
| `https://<N8N_DOMAIN_NAME>` | n8n editor | n8n's login; webhook, form, MCP and public-API paths are refused |

| File | Content |
|---|---|
| [`compose.server.yaml`](../compose.server.yaml) | Override of `docker-compose.yml`: closed ports, public addresses, Caddy |
| [`deploy/Caddyfile`](../deploy/Caddyfile) | The two sites |
| `deploy/users.caddy` | User name and password hash; exists on the server only |

Commands marked *laptop* run in PowerShell in the repository folder; commands marked *server* run in an SSH session on the server.

## 1. Server

- AWS EC2 `t3.small`, Ubuntu.
- A 30 GB disk. The default 8 GB is too small for the images.
- Security group, inbound: 22 (SSH, preferably from your own address only), 80 and 443. Open nothing else.
- Two DuckDNS subdomains, both pointing to the server's public IP. Without an Elastic IP the address changes when the instance is stopped; a reboot keeps it.

Server, once:

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile && echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker ubuntu && exit
```

Log in again so that the group change applies. `docker compose version` must be 2.24 or newer.

If the disk was enlarged after the server was created:

```bash
sudo growpart /dev/nvme0n1 1 && sudo resize2fs /dev/nvme0n1p1 && df -h /
```

## 2. Copy the code and the n8n data

Only one n8n instance may run at a time, or scheduled workflows run twice. Stop the laptop's n8n first; this also makes the copy of its database consistent.

Laptop:

```powershell
$KEY = "C:\path\to\key.pem"
$SERVER = "ubuntu@<DOMAIN_NAME>"
New-Item -ItemType Directory -Force "$HOME\capstone-transfer" | Out-Null

docker compose stop n8n
docker run --rm -v n8n_capstone_data:/data -v "$HOME\capstone-transfer:/backup" caddy:2.11.7-alpine sh -c "cd /data && tar czf /backup/n8n_data.tgz config nodes database.sqlite*"
git archive --format=tar.gz -o "$HOME\capstone-transfer\code.tgz" HEAD

ssh -i $KEY $SERVER "mkdir -p capstone capstone-transfer"
scp -i $KEY "$HOME\capstone-transfer\code.tgz" "$HOME\capstone-transfer\n8n_data.tgz" "${SERVER}:capstone-transfer/"
scp -i $KEY .env "${SERVER}:capstone/.env"
```

The volume copy brings the workflows, their credentials and the key that decrypts them (`config`). `n8n_data.tgz` and `.env` are secrets: delete the transfer files on both machines once the server is verified.

Server:

```bash
cd ~/capstone && tar xzf ~/capstone-transfer/code.tgz
docker volume create n8n_capstone_data
docker run --rm -v n8n_capstone_data:/data -v ~/capstone-transfer:/backup caddy:2.11.7-alpine sh -c 'cd /data && tar xzf /backup/n8n_data.tgz && chown -R 1000:1000 /data'
chmod 600 .env
sed -i '/^TEST_DATABASE_URL=/d' .env
printf '\nDOMAIN_NAME=<name>.duckdns.org\nN8N_DOMAIN_NAME=<n8n-name>.duckdns.org\nCOMPOSE_FILE=docker-compose.yml:compose.server.yaml\n' >> .env
```

The two domain values are host names, without `https://`. `COMPOSE_FILE` makes every `docker compose` command in this folder use both files.

## 3. Dashboard password

Server:

```bash
read -rsp 'Password dashboard: ' P; echo; echo "analyst $(docker run --rm caddy:2.11.7-alpine caddy hash-password --plaintext "$P")" > deploy/users.caddy; unset P
```

The user name is `analyst`. To change the password, run the command again and then `docker compose restart caddy`.

## 4. Build and start

Server. The images are built one at a time because the server is small.

```bash
docker compose build api && docker compose build dashboard && docker compose up -d && docker compose ps
```

The dashboard has the public API address built into it, so rebuild it after changing `DOMAIN_NAME`.

## 5. Checks

- `https://<DOMAIN_NAME>` and `https://<DOMAIN_NAME>/api/health` ask for the password.
- `https://<N8N_DOMAIN_NAME>` shows the n8n login, and `https://<N8N_DOMAIN_NAME>/webhook/review` answers *Not available from outside*.
- Ports 3000, 8000 and 5678 do not answer from outside.
- The workflows are published in n8n. Use a strong n8n password and turn on two-factor authentication.
- A review run from the dashboard sends the digest email, and its links open the public address.
- The Google OAuth app is *In production*; in *Testing* its refresh tokens expire after 7 days.
- After `sudo reboot` the services come back by themselves.

If Caddy cannot get a certificate (`docker compose logs caddy`), check that the DuckDNS names point to the server and that ports 80 and 443 are open, then `docker compose restart caddy`.

## 6. Change the code

Copy the changed files (or a new archive) to `~/capstone`, then repeat step 4. A change in `deploy/Caddyfile` alone needs `docker compose restart caddy`.

## 7. Fall back to the laptop

Server: `docker compose stop n8n`. Laptop: `docker compose start n8n`. Links in new emails point to `localhost` again. Reviews and decisions are in Neon and stay; n8n's execution history on the server is not copied back.

## 8. After use

Terminate the instance. This deletes its disk, including the copied secrets.
