# How LANEye works

One process does everything. FastAPI answers the API and holds the WebSocket clients, and a task beside it scans every `scanning.interval` seconds. The files are in `laneye/`.

Every request and every WebSocket passes a guard in `main.py` first. Without a token in the settings it lets this machine in and nobody else, with one it lets in whoever carries it, and in both cases it turns away web pages from other addresses.

## One scan, from start to end

1. `scanner.py` sends an ARP request to every address of the subnet with scapy, and waits `scanning.timeout` seconds for the answers.
2. Each answer gives an address and a MAC address. The maker is looked up from the first half of the MAC address and the name from reverse DNS.
3. The addresses ending in .1 and .254 are pinged when they did not answer, since a gateway may ignore ARP from this host.
4. `main.py` compares the result with the hosts already in the database. An address that was never seen is new, and so is a MAC address that was never seen, even on a known address. A known address that did not answer is marked offline, and one that is offline already is not reported again.
5. `database.py` writes the hosts, and an event for each change of state.
6. `notifications.py` sends a message about the new hosts and one about those that are gone, to each channel that is filled in.
7. `exporters.py` updates the counts that Prometheus reads, and sends the hosts to Elasticsearch when that is on.
8. Every WebSocket client gets the hosts and the totals.

## What is kept

| Table | Holds |
|---|---|
| `hosts` | One row for each address: MAC address, maker, name, state, first and last time seen |
| `host_events` | When a host was discovered, went offline or came back, and when another device took its address |
| `scan_history` | Made for the totals of each scan, not filled yet |

## Not joined up yet

- `InfluxDBExporter` in `exporters.py` is written and the server does not call it.
- `frontend/` holds React components without a build. Once built into `frontend/dist`, the server offers that folder under `/static`.
