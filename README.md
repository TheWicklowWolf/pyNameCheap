![Build Status](https://github.com/TheWicklowWolf/pyNameCheap/actions/workflows/main.yml/badge.svg)
![Docker Pulls](https://img.shields.io/docker/pulls/thewicklowwolf/pynamecheap.svg)

NameCheap Domain IP Updater.

## Run using docker-compose

```yaml
services:
  pynamecheap:
    image: thewicklowwolf/pynamecheap:latest
    container_name: pynamecheap
    environment:
      - domain=domain.com
      - hosts=a,b,c
      - ddns_password=password
      - refresh_interval=600
    volumes:
      - /etc/localtime:/etc/localtime:ro
    restart: unless-stopped
```

---
## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `domain` | *required* | Your domain, e.g. `example.com` |
| `hosts` | *required* | Comma-separated hosts to update. `@` is the root domain. Match the case used in your NameCheap account |
| `ddns_password` | *required* | The Dynamic DNS password from your domain's Advanced DNS settings |
| `refresh_interval` | `600` | Seconds between IP checks |
| `force_update_interval` | `86400` | Seconds before an unchanged IP is sent again. `0` sends on every check |
| `heartbeat_interval` | `3600` | Seconds between "Still checking" log lines. `0` logs every check |
| `log_level` | `INFO` | Set to `DEBUG` to log every check |

The container exits with an error if `domain`, `hosts` or `ddns_password` is missing.

## How it works

- The public IP is checked every `refresh_interval` seconds.
- NameCheap is only updated when the IP changes, once at startup, after a failed update, and once every `force_update_interval`.
- To update only on a change, set `force_update_interval` to a very large number such as `31536000`.

---

https://hub.docker.com/r/thewicklowwolf/pynamecheap

