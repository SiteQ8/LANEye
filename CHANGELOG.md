# Changelog

## 1.2.1, 23 December 2026

- Another device on a known address is reported as new. Before, LANEye compared addresses alone, so a stranger that took the address of the printer went unnoticed
- A scan started by hand sends a message about the new devices it finds. Before, it wrote them down in silence, and the scan in the background then took them for known
- The hosts of another subnet, scanned by hand, are no longer reported as gone a minute later
- A message that Telegram, Slack, Discord or a webhook refuses is written down as failed. Before, the log said it was sent
- No channel is on until you list it. Before, the sample settings sent the first message to addresses that were never filled in
- A device whose name holds `<` can no longer spoil the message about it on Telegram
- The libraries are at their versions of December 2026, which need Python 3.11 or later

## 1.2.0, 22 December 2026

**Start it with `python3 -m laneye`, or with `laneye` after `pip install .`.** `uvicorn main:app` no longer works, because the files in the root were a second copy of the package and are gone.

- LANEye answers its own machine only. To open it to the network, set `server.host` and a `server.token`, which every call then has to carry. Before, it answered anybody who could reach the port
- Web pages on other addresses can no longer call the API or listen on the WebSocket. Before, any page open in the browser could do both
- A host that stops answering is reported once, not after every scan, and Prometheus sees the hosts that are offline
- The section `server` of `config.yaml` is read
- The installed command starts

## 1.1.0

The API, the database, messages to five channels, and results for Prometheus and Elasticsearch.
