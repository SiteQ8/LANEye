# Changelog

## 1.2.0, 22 December 2026

**Start it with `python3 -m laneye`, or with `laneye` after `pip install .`.** `uvicorn main:app` no longer works, because the files in the root were a second copy of the package and are gone.

- LANEye answers its own machine only. To open it to the network, set `server.host` and a `server.token`, which every call then has to carry. Before, it answered anybody who could reach the port
- Web pages on other addresses can no longer call the API or listen on the WebSocket. Before, any page open in the browser could do both
- A host that stops answering is reported once, not after every scan, and Prometheus sees the hosts that are offline
- The section `server` of `config.yaml` is read
- The installed command starts

## 1.1.0

The API, the database, messages to five channels, and results for Prometheus and Elasticsearch.
