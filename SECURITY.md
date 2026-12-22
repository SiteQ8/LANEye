# Security

## Reporting a problem

Write to [site@hotmail.com](mailto:site@hotmail.com) and leave it out of the public issues. Say what the problem is, how to reproduce it and what it lets someone do. You should hear back within 48 hours.

Fixes go into the latest version, 1.2.

## Running it safely

1. Give it only the `NET_ADMIN` and `NET_RAW` capabilities. That is all it needs.
2. It answers its own machine only, until you set a token and open it to the network. Make the token long, and put a proxy with TLS in front when others share the network.
3. Keep the tokens and passwords of `config.yaml` out of git, and change them when someone leaves.
4. Change the Grafana password on the first sign in, and keep Elasticsearch off the network: the setup in `docker-compose.yml` runs it without a password.
5. Pull the latest version from time to time.
