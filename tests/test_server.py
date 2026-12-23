"""The server without a network: the scanner and the messages are stand-ins."""
import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from laneye import main
from laneye.database import Database
from laneye.exporters import PrometheusExporter


def host(ip, mac="52:54:00:00:00:01", vendor="QEMU/KVM"):
    return {"ip": ip, "mac": mac, "vendor": vendor, "hostname": None, "status": "online"}


@pytest.fixture
def lan(tmp_path, monkeypatch):
    """Hosts that answer the next scan, and the messages that were sent."""
    class Lan:
        answering, sent = [], []

    async def scan_network(subnet=None):
        return [dict(h) for h in lan.answering]

    async def broadcast(message):
        lan.sent.append(message)

    lan = Lan()
    lan.sent = []
    monkeypatch.setattr(main, "db", Database(str(tmp_path / "test.db")))
    monkeypatch.setattr(main, "prom_exporter", PrometheusExporter())
    monkeypatch.setattr(main.scanner, "subnet", "192.0.2.0/24")
    monkeypatch.setattr(main.scanner, "scan_network", scan_network)
    monkeypatch.setattr(main.notifier, "broadcast", broadcast)
    return lan


@pytest.mark.asyncio
async def test_a_host_that_leaves_is_reported_once(lan):
    await main.db.initialize()
    lan.answering = [host("192.0.2.1"), host("192.0.2.7")]
    await main.scan_once()
    lan.answering = [host("192.0.2.1")]
    for _ in range(3):
        await main.scan_once()
    assert lan.sent == ["New on the network: 2\n192.0.2.1, maker QEMU/KVM\n192.0.2.7, maker QEMU/KVM\n",
                        "No longer answering: 1\n192.0.2.7\n"]
    assert [e["event_type"] for e in await main.db.get_host_events("192.0.2.7")].count("status_offline") == 1
    assert "laneye_hosts_offline 1" in main.prom_exporter.generate()

    lan.answering = [host("192.0.2.1"), host("192.0.2.7")]
    await main.scan_once()
    lan.answering = [host("192.0.2.1")]
    await main.scan_once()
    assert len(lan.sent) == 3  # it came back and left again


@pytest.mark.asyncio
async def test_another_device_on_a_known_address_is_new(lan):
    await main.db.initialize()
    printer, laptop = host("192.0.2.12", "3C:D9:2B:00:00:12", "HP"), host("192.0.2.35", "A4:83:E7:00:00:35", "Apple")
    lan.answering = [printer, laptop]
    await main.scan_once()
    lan.sent.clear()

    stranger = host("192.0.2.12", "B8:27:EB:00:00:77", "Raspberry Pi")
    lan.answering = [stranger, laptop]
    for _ in range(3):
        await main.scan_once()
    assert lan.sent == ["New on the network: 1\n192.0.2.12, maker Raspberry Pi\n"]

    # the printer comes back to its own address, and then both answer on it: neither is new any more
    lan.sent.clear()
    for lan.answering in ([printer, laptop], [printer, stranger, laptop], [printer, stranger, laptop]):
        await main.scan_once()
    assert lan.sent == []
    assert [e["event_type"] for e in await main.db.get_host_events("192.0.2.12")].count("mac_changed") == 1


@pytest.mark.asyncio
async def test_a_gateway_that_answers_a_ping_first_is_not_new_twice(lan):
    await main.db.initialize()
    lan.answering = [host("192.0.2.1", "N/A", "Unknown")]
    await main.scan_once()
    lan.answering = [host("192.0.2.1", "00:1B:54:00:00:01", "Cisco")]
    await main.scan_once()
    lan.answering = [host("192.0.2.1", "N/A", "Unknown")]
    await main.scan_once()
    assert lan.sent == ["New on the network: 1\n192.0.2.1, maker Unknown\n"]


@pytest.mark.asyncio
async def test_a_scan_by_hand_tells_what_it_finds(lan):
    await main.db.initialize()
    lan.answering = [host("192.0.2.1")]
    await main.scan_once()
    lan.sent.clear()

    lan.answering = [host("192.0.2.1"), host("192.0.2.77", "B8:27:EB:00:00:77", "Raspberry Pi")]
    await main.trigger_scan()
    await main.scan_once()
    assert lan.sent == ["New on the network: 1\n192.0.2.77, maker Raspberry Pi\n"]

    # the hosts of another subnet are not gone because the scan in the background does not look there
    lan.sent.clear()
    lan.answering = [host("198.51.100.7", "3C:D9:2B:00:00:07", "HP")]
    await main.trigger_scan(main.ScanRequest(subnet="198.51.100.0/24"))
    lan.answering = [host("192.0.2.1"), host("192.0.2.77", "B8:27:EB:00:00:77", "Raspberry Pi")]
    await main.scan_once()
    assert lan.sent == ["New on the network: 1\n198.51.100.7, maker HP\n"]


async def ask(path, client="192.0.2.50", **headers):
    """The code LANEye answers to a request from this address."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app, client=(client, 5000)),
                                 base_url="http://localhost:8000") as http:
        return (await http.get(path, headers=headers)).status_code


@pytest.mark.asyncio
async def test_without_a_token_only_this_machine_is_answered():
    assert await ask("/api/scanner/status", client="127.0.0.1") == 200
    assert await ask("/api/scanner/status", client="::1") == 200
    assert await ask("/api/scanner/status") == 403
    assert await ask("/health") == 403
    # a page elsewhere that has its own name lead here
    assert await ask("/api/scanner/status", client="127.0.0.1", host="rebound.example:8000") == 403


@pytest.mark.asyncio
async def test_with_a_token_whoever_brings_it_is_answered(monkeypatch):
    monkeypatch.setattr(main, "server", {"token": "a-long-secret"})
    assert await ask("/api/scanner/status") == 401
    assert await ask("/api/scanner/status", client="127.0.0.1") == 401
    assert await ask("/api/scanner/status", authorization="Bearer wrong") == 401
    assert await ask("/api/scanner/status", authorization="Bearer a-long-secret", host="lan.example") == 200
    assert await ask("/health") == 200


@pytest.mark.asyncio
async def test_a_web_page_from_elsewhere_is_refused(monkeypatch):
    monkeypatch.setattr(main, "server", {"origins": ["http://localhost:5173"]})
    status = "/api/scanner/status"
    assert await ask(status, client="127.0.0.1", origin="https://elsewhere.example") == 403
    assert await ask(status, client="127.0.0.1", origin="null") == 403
    assert await ask(status, client="127.0.0.1", origin="http://localhost:8000") == 200
    assert await ask(status, client="127.0.0.1", origin="http://localhost:5173") == 200


def test_the_websocket_asks_too(monkeypatch):
    def opens(token="", client=("127.0.0.1", 5000), **headers):
        monkeypatch.setattr(main, "server", {"token": token})
        browser = TestClient(main.app, client=client)
        try:
            with browser.websocket_connect("ws://localhost:8000/ws", headers=headers):
                return True
        except WebSocketDisconnect:
            return False

    assert opens()
    assert not opens(client=("192.0.2.50", 5000))
    assert not opens(origin="https://elsewhere.example")
    assert not opens(token="a-long-secret")
    assert opens(token="a-long-secret", authorization="Bearer a-long-secret", client=("192.0.2.50", 5000))


def test_no_page_elsewhere_may_read_the_answers():
    headers = {"Origin": "https://elsewhere.example", "Access-Control-Request-Method": "GET"}
    client = TestClient(main.app, base_url="http://localhost:8000", client=("127.0.0.1", 5000))
    assert "access-control-allow-origin" not in client.options("/api/hosts", headers=headers).headers


def test_the_command_needs_a_token_to_open_to_the_network(monkeypatch):
    started = []
    monkeypatch.setattr(main.uvicorn, "run", lambda app, host, port: started.append((host, port)))
    for settings, wanted in [({}, [("127.0.0.1", 8000)]),
                             ({"host": "0.0.0.0", "port": 9000, "token": "a-long-secret"}, [("0.0.0.0", 9000)])]:
        monkeypatch.setattr(main, "server", settings)
        started.clear()
        main.run()
        assert started == wanted
    monkeypatch.setattr(main, "server", {"host": "0.0.0.0"})
    with pytest.raises(SystemExit, match="server.token is empty"):
        main.run()


def test_as_it_comes_it_answers_this_machine_only():
    assert main.load_config("config.yaml")["server"] == {
        "host": "127.0.0.1", "port": 8000, "token": "", "origins": []}
