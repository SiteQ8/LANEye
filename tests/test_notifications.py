"""The messages against a small server on this machine that takes them or refuses them."""
import logging

import pytest
import pytest_asyncio
from aiohttp import web

from laneye.notifications import NotificationManager

STRANGER = "New on the network: 1\n192.0.2.9, maker Unknown <b>camera & co\n"


@pytest_asyncio.fixture
async def desk(monkeypatch):
    """Keeps what arrives, and answers with the number the test sets."""
    class Desk:
        status, bodies = 200, []

    desk = Desk()
    desk.bodies = []

    async def take(request):
        desk.bodies.append(await request.json())
        return web.Response(status=desk.status)

    app = web.Application()
    app.router.add_post("/{rest:.*}", take)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    desk.url = "http://127.0.0.1:%d" % site._server.sockets[0].getsockname()[1]
    monkeypatch.setattr("laneye.notifications.TELEGRAM", desk.url)
    yield desk
    await runner.cleanup()


def manager(desk, *channels):
    return NotificationManager({
        "enabled": True, "channels": list(channels),
        "telegram": {"bot_token": "123:secret", "chat_id": "7"},
        "slack": {"webhook_url": desk.url + "/slack"},
        "discord": {"webhook_url": desk.url + "/discord"},
        "webhook": {"url": desk.url + "/hook"},
    })


@pytest.mark.asyncio
async def test_a_refused_message_is_not_called_sent(desk, caplog):
    caplog.set_level(logging.INFO)
    desk.status = 401
    await manager(desk, "telegram", "slack", "discord", "webhook").broadcast(STRANGER)
    assert caplog.text.count("answered 401") == 4
    assert "sent" not in caplog.text
    assert "secret" not in caplog.text  # the token is part of the Telegram address


@pytest.mark.asyncio
async def test_the_name_a_device_gives_itself_does_no_harm(desk, caplog):
    caplog.set_level(logging.INFO)
    await manager(desk, "telegram", "slack", "discord", "webhook").broadcast(STRANGER)
    telegram, slack, discord, hook = desk.bodies
    assert telegram == {"chat_id": "7", "text": STRANGER}
    assert "&lt;b&gt;camera &amp; co" in slack["text"]
    assert discord["allowed_mentions"] == {"parse": []}
    assert hook == {"source": "laneye", "message": STRANGER}
    assert caplog.text.count("sent") == 4


@pytest.mark.asyncio
async def test_nothing_leaves_until_a_channel_is_listed(desk):
    for channels in ([], None):
        await NotificationManager({"enabled": True, "channels": channels, "webhook": {"url": desk.url}}).broadcast(STRANGER)
    assert desk.bodies == []


def test_the_sample_settings_list_no_channel():
    import yaml
    settings = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    assert settings["notifications"]["channels"] == []
