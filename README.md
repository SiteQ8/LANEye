<!-- logo -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/about/logo-dark.svg">
    <img src="docs/about/logo.svg" height="84" alt="LANEye">
  </picture>
</p>
<!-- /logo -->

# LANEye

LANEye watches one subnet. Every minute it asks each address whether a host is there, keeps what it finds in a local database, and sends a message when a new host appears or a known one stops answering.

It is a Python server that answers through an API. [The demo page](https://siteq8.github.io/LANEye/) shows how the results read, with made up hosts: it scans nothing.

<a href="https://siteq8.github.io/LANEye/"><img src="docs/about/shot-en.webp" width="820" alt="The demo: a square for each address of the subnet, lit where a host answers, beside the count of hosts and what changed lately"></a>

## What it does

- **Finds hosts.** It sends an ARP request to every address of the subnet, then pings the addresses ending in .1 and .254 if they did not answer.
- **Names them.** The maker comes from the first half of the MAC address, looked up in a short built in list, and the name from reverse DNS. A maker that is not on the list is shown as Unknown.
- **Remembers them.** A SQLite file keeps each host with the first and last time it was seen, and an event each time its state changes.
- **Sends messages** to Telegram, Slack, Discord, email or a webhook of your own.
- **Passes results on.** Prometheus can read the counts from `/metrics`, and every scan can also be sent to Elasticsearch.

## Run it

ARP needs raw network access, so it runs as root or with the `NET_ADMIN` and `NET_RAW` capabilities, on Linux.

With Docker:

```bash
git clone https://github.com/SiteQ8/LANEye.git
cd LANEye
# set the interface and the subnet in config.yaml first
docker-compose up -d
```

Without Docker, with Python 3.9 or later:

```bash
sudo apt install libpcap-dev
pip install -r requirements.txt
# in config.yaml, set database.path to a file you can write to, such as laneye.db
sudo python3 -m laneye
```

`pip install .` gives the same as a command, `laneye`. It reads `config.yaml` in the folder you start it from, or the file you name in `LANEYE_CONFIG`.

Then open http://localhost:8000/docs, where every call of the API can be tried from the browser.

```bash
curl http://localhost:8000/api/hosts?status=online
curl http://localhost:8000/api/export/csv -o hosts.csv
```

Prometheus with Grafana, or Elasticsearch with Kibana, start beside it with `docker-compose --profile monitoring up -d` and `docker-compose --profile elk up -d`. [DEPLOY.md](DEPLOY.md) has the addresses and a service file for systemd.

## Settings

They are in [config.yaml](config.yaml), where each line says what it does. The ones to change first:

| Setting | As it comes | What it does |
|---|---|---|
| `scanning.interface` | `eth0` | The network card the requests leave from |
| `scanning.subnet` | `192.168.1.0/24` | The addresses to look over |
| `scanning.interval` | `60` | Seconds between scans |
| `database.path` | `/data/laneye.db` | Where the hosts are kept |
| `server.host` | `127.0.0.1` | The address it answers on. `0.0.0.0` opens it to the network and needs a token |
| `server.token` | empty | Once it is set, every call has to carry it |
| `notifications.channels` | telegram, slack, webhook | The channels to use, once each is filled in |
| `elk.enabled` | `false` | Whether each scan is sent to Elasticsearch |

## From another machine

As it comes, LANEye answers its own machine only. To open it to the network, make a token, put it in `server.token`, and set `server.host` to `0.0.0.0`. It does not start on an open address without one.

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
curl -H "Authorization: Bearer the-token" http://192.168.1.5:8000/api/hosts
```

On `/docs` the button Authorize takes the token. A web page on another address may call the API only when `server.origins` names it.

## The API

| Call | What it returns |
|---|---|
| `GET /api/hosts` | All the hosts, or some of them with `?status=online` and `?vendor=Apple` |
| `GET /api/hosts/{ip}` | One host |
| `DELETE /api/hosts/{ip}` | Forgets a host |
| `POST /api/scan` | Scans now and returns what it found; the body may name another subnet |
| `GET /api/stats` | How many hosts, how many online, and when the last scan ran |
| `GET /api/scanner/status` | What the scanner is doing |
| `GET /api/export/json`, `GET /api/export/csv` | The whole list as a file |
| `GET /metrics` | The counts for Prometheus |
| `GET /health` | Whether it is up |
| `WS /ws` | A message after every scan; send `scan` or `stats` to ask for one |

## Limits

- There is one token and no accounts. Whoever has it can start a scan or delete a host, and it travels in the clear, so put a proxy with TLS in front on a network you do not trust.
- It covers the subnet it is plugged into. ARP does not cross a router, and a host that is asleep or silent is reported as gone.
- It has no web interface of its own yet. `frontend/` holds the start of one in React, and the page in `docs/` is a demo.
- The hosts in the demo are samples that only show how the tool works.

Scanning a network that is not yours may be an offence. Run LANEye only on networks you own or have written permission to test.

## Files

| File | What it does |
|---|---|
| `laneye/main.py` | The server: the scan in the background, the API and the WebSocket |
| `laneye/scanner.py` | ARP, ping, makers and names |
| `laneye/database.py` | The SQLite tables |
| `laneye/notifications.py` | The five message channels |
| `laneye/exporters.py` | Elasticsearch, Prometheus and InfluxDB; the server uses the first two |
| `tests/` | `pip install -e ".[dev]"`, then `pytest tests/` |

[architecture.md](architecture.md) follows one scan from the first request to the last message.

<!-- about -->
## The author and the book

<a href="https://cyberingulf.3li.info/"><img src="docs/about/books-en.webp" width="360" align="right" alt="The two books standing side by side, the English textbook in front and the Arabic reference behind it"></a>

LANEye is by [Ali AlEnezi](https://3li.info), a senior security architect in Kuwait who leads security architecture at one of the largest financial institutions in the country and chairs cybersecurity risk committees in the financial sector in Kuwait and the Arabian Gulf.

Its information is used to update his textbook, [Cybersecurity in the Gulf](https://cyberingulf.3li.info/). Each way of finding hosts that joins the tool is tried for what it sees and what it misses, so the book can say how far an automatic count of devices is to be trusted. It adds:

- A live count of hosts to hold against the written asset register, which shows what the register missed (chapter 5, Principles of Security Engineering and Risk)
- How a device plugged into an office port without approval comes to light, and when it stays hidden (chapter 8, Network and Cloud Security, Residency and Sovereignty)
- A small source of telemetry: host counts and events sent on to Prometheus and Elasticsearch (chapter 19, Security Operations, Threat Intelligence and Incident Response)

The [About page](https://siteq8.github.io/LANEye/about/) shows where each of these lands in the book.

<br clear="both">

<div dir="rtl">

## عن الأداة والكتاب

<a href="https://gulfcyber.3li.info/"><img src="docs/about/books-ar.webp" width="360" align="left" alt="الكتابان واقفان جنبا إلى جنب، المرجع العربي في الأمام والكتاب الإنجليزي خلفه"></a>

تراقب LANEye شبكة فرعية واحدة، فتسجل الأجهزة التي تجيب فيها وتحفظ ما رأته في قاعدة بيانات محلية، وترسل تنبيها حين يظهر جهاز جديد أو يغيب جهاز معروف.

الأداة من إعداد [علي العنزي](https://3li.info)، وهو مهندس وقيادي في أمن المعلومات يقود هندسة الأمن في إحدى كبرى المؤسسات المالية في الكويت، ويرأس لجانا لمخاطر الأمن السيبراني في القطاع المالي في الكويت والخليج العربي.

تستخدم معلومات الأداة في تحديث كتابه [«المرجع الخليجي الشامل في الأمن السيبراني»](https://gulfcyber.3li.info/).

كل طريقة كشف تضاف إلى الأداة تجرب ليعرف ما تراه من الأجهزة وما يفوتها، فيذكر الكتاب حدودها في كلامه عن التحكم في الوصول إلى الشبكة.

- جرد حي لأجهزة الشبكة يقارن به سجل الأصول المكتوب، فيظهر ما فات السجل (الفصل 3، إدارة المخاطر)
- كيف ينكشف جهاز وصل بمنفذ في المكتب دون علم فريق الشبكة، ومتى لا ينكشف (الفصل 7، أمن الشبكات)
- مصدر صغير للمراقبة: أعداد الأجهزة وأحداثها ترسل إلى Prometheus وElasticsearch (الفصل 14، مراقبة الأمن والعمليات الأمنية)

في [صفحة عن الأداة](https://siteq8.github.io/LANEye/about/ar/) موضع كل إضافة من فصول الكتاب.

<br clear="both">

</div>
<!-- /about -->

## License

MIT, see [LICENSE](LICENSE).
