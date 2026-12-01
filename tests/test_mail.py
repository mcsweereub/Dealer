from __future__ import annotations

from datetime import UTC, date, datetime
from email.message import EmailMessage

from dealer.feeds import FeedPoller
from dealer.mail import MailConfig, MailError, MailSource, label_for, parse_email
from dealer.store import Store


def mail(subject: str, sender: str, text: str = "", html: str | None = None, mid: str = "<1@x>") -> bytes:
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, sender, "me@example.com"
    m["Date"], m["Message-ID"] = "Mon, 30 Nov 2026 07:10:00 +0000", mid
    m.set_content(text or "see the html part")
    if html:
        m.add_alternative(html, subtype="html")
    return m.as_bytes()


GOOGLE = mail("Prices for your tracked flight to Lisbon have dropped", "Google Flights <noreply-travel@google.com>",
              "London to Lisbon, Sat 10 Apr - Wed 14 Apr. Now £89 (was £120). TAP Air Portugal, nonstop.",
              '<p>London to Lisbon now <b>£89</b></p><a href="https://www.google.com/travel/flights?tfs=abc">View</a>'
              '<a href="https://www.google.com/unsubscribe">Unsubscribe</a>', mid="<g1@google.com>")
JACKS = mail("Tokyo from £399 return 🇯🇵", "Jack's Flight Club <deals@jacksflightclub.com>",
             "Flights from London Heathrow to Tokyo. https://jacksflightclub.com/deal/123", mid="<j1@jfc>")
DUBLIN = mail("Dublin to New York from €279", "deals@jacksflightclub.com", "From Dublin.", mid="<j2@jfc>")
RECEIPT = mail("Your booking confirmation", "Skyscanner <no-reply@skyscanner.net>", "£250 paid", mid="<s1@sky>")


def test_parse_alert_emails():
    g = parse_email(GOOGLE)
    assert g and g.feed == "Google Flights alert" and g.destination == "LIS"
    assert (g.price, g.currency, g.origin_match) == (89, "GBP", "london")
    assert g.link == "https://www.google.com/travel/flights?tfs=abc" and g.guid == "mail:<g1@google.com>"
    j = parse_email(JACKS)
    assert (j.feed, j.price, j.destination, j.origin_match) == ("Jack's Flight Club", 399, "TYO", "london")
    assert j.link == "https://jacksflightclub.com/deal/123"
    d = parse_email(DUBLIN)
    assert d.origin_match == "other" and d.destination == "NYC"
    assert parse_email(RECEIPT) is None
    assert label_for("x@news.kayak.com") == "Kayak alert" and label_for("a@b.org") == "b.org"


class FakeIMAP:
    """Records every command; only read-only access is allowed."""

    def __init__(self, messages: dict[bytes, bytes], fail_login: bool = False):
        self.messages = messages
        self.log: list[tuple] = []
        self.fail_login = fail_login

    def select(self, folder, readonly=False):
        assert readonly is True
        self.log.append(("select", folder))
        return "OK", [b"3"]

    def search(self, charset, *criteria):
        self.log.append(("search", criteria))
        sender = criteria[-1].strip('"')
        hits = [n for n, raw in self.messages.items() if sender.encode() in raw]
        return "OK", [b" ".join(hits)]

    def fetch(self, num, what):
        assert "PEEK" in what  # never sets \\Seen
        self.log.append(("fetch", num, what))
        raw = self.messages[num]
        if "HEADER.FIELDS" in what:
            mid = next(line for line in raw.split(b"\n") if line.lower().startswith(b"message-id"))
            return "OK", [(b"hdr", mid + b"\r\n\r\n")]
        return "OK", [(b"1 (BODY[] {n}", raw), b")"]

    def store(self, *a):  # pragma: no cover - must never be called
        raise AssertionError("mailbox must stay untouched")

    def logout(self):
        self.log.append(("logout",))


CFG = MailConfig("imap.example.com", "me@example.com", "s3cr3t-xyzw")


def test_poll_mail_into_spotted_read_only():
    imap = FakeIMAP({b"1": GOOGLE, b"2": JACKS, b"3": RECEIPT, b"4": DUBLIN})
    src = MailSource(CFG, connect=lambda cfg: imap)
    store = Store(":memory:")
    store.put_settings({"feed_urls": []})
    now = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    poller = FeedPoller(store, now=lambda: now, mail=src)
    cfg = store.get_settings()
    assert poller.due(cfg)
    run = poller.poll(cfg)
    assert run.errors == [] and run.new == 3  # Google, Jack's (London) + Dublin (stored as other)
    assert {i["feed"] for i in store.feed_items(origins=("london",))} == {"Google Flights alert", "Jack's Flight Club"}
    searches = [e for e in imap.log if e[0] == "search"]
    assert searches[0][1][:2] == ("SINCE", "16-Nov-2026") and len(searches) == len(cfg["mail_senders"])
    assert imap.log[-1] == ("logout",)

    # Second poll: messages already stored are skipped after a header-only fetch.
    imap.log.clear()
    assert poller.poll(store.get_settings()).new == 0
    assert not [e for e in imap.log if e[0] == "fetch" and e[2] == "(BODY.PEEK[])" and e[1] != b"3"]
    src_row = poller.sources(store.get_settings())[-1]
    assert src_row["name"] == "Email alerts" and src_row["error"] is None


def test_login_failure_hides_password():
    import imaplib

    def bad(cfg):
        raise imaplib.IMAP4.error(f"[AUTHENTICATIONFAILED] Invalid credentials for {cfg.password}")

    src = MailSource(CFG, connect=bad)
    try:
        src.fetch(["x"], date(2026, 11, 1))
    except MailError as e:
        assert "s3cr3t-xyzw" not in str(e) and "login failed" in str(e)
    else:
        raise AssertionError("expected MailError")


def test_airline_sale_senders_and_migration(tmp_path):
    from dealer.mail import DEFAULT_SENDERS, OLD_DEFAULT_SENDERS, label_for, parse_email

    assert {"easyjet.com", "wizzair.com", "ryanair.com"} <= set(DEFAULT_SENDERS)
    assert label_for("easyJet <news@email.easyjet.com>") == "easyJet sale"
    assert label_for("Wizz Air <info@news.wizzair.com>") == "Wizz Air sale"
    sale = (b"From: easyJet <news@email.easyjet.com>\r\nSubject: Winter sale: seats from \xc2\xa319.99\r\n"
            b"Message-ID: <s1@x>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nFly from London Gatwick to Geneva.\r\n")
    item = parse_email(sale)
    assert item and item.feed == "easyJet sale" and item.price == 19.99 and item.origin_match == "london"
    for subject in (b"Check-in is now open", b"Your boarding pass", b"Manage your booking", b"Flight update"):
        assert parse_email(b"From: news@wizzair.com\r\nSubject: " + subject + b"\r\n\r\nx") is None

    # A saved, untouched sender list picks up the new senders; an edited one is left alone.
    db = tmp_path / "s.sqlite3"
    Store(db).put_settings({"mail_senders": OLD_DEFAULT_SENDERS})
    assert Store(db).get_settings()["mail_senders"] == DEFAULT_SENDERS
    Store(db).put_settings({"mail_senders": ["mine.example"]})
    assert Store(db).get_settings()["mail_senders"] == ["mine.example"]
