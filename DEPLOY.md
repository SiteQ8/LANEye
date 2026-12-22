# Running LANEye for good

[The README](README.md) has the short version. This page adds the monitoring stacks and a service file.

## Docker

```bash
git clone https://github.com/SiteQ8/LANEye.git
cd LANEye
docker compose up -d
```

The container uses the network of the host, because ARP has to leave from the real network card. The API is then at http://localhost:8000.

### With Prometheus and Grafana

Prometheus runs in a network of its own, so LANEye has to be open to it. Set `server.host` to `0.0.0.0` and a token in `config.yaml`, put the same token in `prometheus.yml`, then:

```bash
docker compose --profile monitoring up -d
```

| What | Where |
|---|---|
| Grafana | http://localhost:3001, account `admin`, password `admin`: change it on the first sign-in |
| Prometheus | http://localhost:9090 |

### With Elasticsearch and Kibana

Set `elk.enabled` to `true` in `config.yaml`, then:

```bash
docker compose --profile elk up -d
```

| What | Where |
|---|---|
| Kibana | http://localhost:5601 |
| Elasticsearch | http://localhost:9200, without a password in this setup, so keep it off the network |

## As a systemd service

Put the clone in `/opt/laneye`, install the requirements, set `database.path` in `config.yaml`, and save this as `/etc/systemd/system/laneye.service`:

```ini
[Unit]
Description=LANEye
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/laneye
ExecStart=/usr/bin/python3 -m laneye
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now laneye
```

To reach it from another machine, set a token as [the README](README.md#from-another-machine) shows. With a proxy on the same machine that has TLS and a sign-in, leave `server.host` as it is, set the token, and let the proxy add it. In nginx:

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Authorization "Bearer the-token";
}
```
