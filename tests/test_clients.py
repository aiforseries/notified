"""Tests for clients: the profile, the import, which updates may affect whom, extensions and the client digest.
Run: python tests/test_clients.py  (no network, no window)"""
from __future__ import annotations

import base64
import inspect
import io
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import webview  # noqa: E402
from test_filings import bad, client, form, make_api, ok, rule  # noqa: E402

import test_filings  # noqa: E402
from notified import clientapi, clientdigest, clients as cl, compliance  # noqa: E402
from notified.clientdigest import file_name  # noqa: E402
from notified.models import Item  # noqa: E402

T = date.today()


class Dialogs:
    """Answers the file dialogs with what the test wants."""
    def __init__(self, answer=None):
        self.answer, self.asked = answer, []

    def create_file_dialog(self, kind, **k):
        self.asked.append((kind, k))
        return self.answer


def item(n: int, title: str, days: int = 2, source="sebi_circulars", regulator="SEBI", kind="Circular", ref="") -> Item:
    return Item(source_id=source, regulator=regulator, doc_type=kind, title=title, date=T - timedelta(days=days), url=f"https://example.org/{n}", ref_no=ref)


SEBI = item(1, "Extension of timeline for the related party transactions framework of listed entities")
NBFC = item(2, "Reserve Bank of India (Non-Banking Financial Companies - Credit Risk Management) Amendment Directions, 2026", 3, "rbi_notifications", "RBI", "Notification")
GST = item(3, f"Seeks to extend the due date for furnishing FORM GSTR-9C to 31 January {T.year + 2}", 4, "cbic_gst_notifications", "CBIC", "Notification")
PF = item(4, "Processing of joint option applications for higher pension", 5, "epfo_circulars", "EPFO")
TEXTILE = item(5, "Production incentive for textile units and RoDTEP rates", 6, "dgft_notifications", "DGFT", "Notification")
RAID = item(6, "Enforcement action: Kaveri Finserv Pvt Ltd fined for KYC lapses", 7, "rbi_notifications", "RBI", "Press Release")
OLD = item(7, "Compliance calendar for listed entities under LODR", 200)


def with_updates(*items) -> object:
    api = make_api()
    st = api._data()
    st.upsert(list(items or (SEBI, NBFC, GST, PF, TEXTILE, RAID, OLD)), T.isoformat() + "T09:00:00")
    st.set_last_run({i.uid for i in items or (SEBI, NBFC, GST, PF, TEXTILE, RAID, OLD)}, T, T.isoformat() + "T09:00:00")
    st.close()
    return api


# ---------------------------------------------------------------- profile

def test_save_client():
    api = make_api()
    c = ok(api.save_client({"name": "  Astra   Components Ltd ", "type": "listed", "facts": {"gst": "yes", "pf": "no", "esi": "", "tds": True},
                            "gst_scheme": "monthly", "watch": "BRSR, brsr, GSTR-9C", "notes": "a\r\nb ", "cin": "l12345mh2001plc123456", "incorporated": "2001-05-06"}))["client"]
    assert (c["name"], c["watch"], c["notes"], c["cin"], c["typeLabel"]) == ("Astra Components Ltd", ["BRSR", "GSTR-9C"], "a\nb", "L12345MH2001PLC123456", "Listed company")
    assert {k: c["facts"][k] for k in ("gst", "pf", "esi", "tds", "nbfc")} == {"gst": "yes", "pf": "no", "esi": "", "tds": "yes", "nbfc": ""}
    again = ok(api.save_client(ok(api.client(c["id"]))["client"]))["client"]   # what the page got can be sent back whole
    assert {**again, "updated": ""} == {**c, "updated": ""}
    part = ok(api.save_client({"id": c["id"], "facts": {"pf": "yes"}}))["client"]
    assert part["facts"]["pf"] == "yes" and part["facts"]["gst"] == "yes" and part["industry"] == "" and part["cin"] == c["cin"]
    for change, words in (({"name": " "}, "name"), ({"type": ""}, "kind"), ({"type": "ltd"}, "kind"), ({"cin": "123"}, "CIN"), ({"incorporated": "2101-01-01"}, "year"),
                          ({"incorporated": (T + timedelta(days=1)).isoformat()}, "future"), ({"facts": {"gst": "perhaps"}}, "GST"), ({"watch": ["--"]}, "watch term"),
                          ({"gst_scheme": "yearly"}, "monthly or quarterly")):
        bad(api.save_client({"id": c["id"], **change}), words)
        assert ok(api.client(c["id"]))["client"] == part, change
    bad(api.save_client({"name": "ASTRA COMPONENTS LIMITED", "type": "private"}), "already")
    bad(api.save_client({"id": 77, "name": "X", "type": "llp"}), "no longer")
    bad(api.save_client({"name": "Meera LLP", "type": "llp", "cin": "U12345MH2001PLC123456"}), "LLPIN")
    assert ok(api.save_client({"name": "Meera LLP", "type": "llp", "cin": "aab-1234"}))["client"]["cin"] == "AAB-1234"


def test_delete_and_undo():
    api = with_updates()
    a, b = client(api, "Alpha Pvt Ltd", tds="yes"), client(api, "Beta Pvt Ltd", tds="yes")
    e = ok(api.add_event(a, "director", T.isoformat(), {"kmp": False}))
    ok(api.set_filing(a, e["filings"][0]["key"], {"state": "filed", "ack": "SRN9"}))
    ok(api.match(a, SEBI.uid, "yes"))
    ok(api.set_agm(a, "2024-25", "2025-09-20"))
    m = ok(api.add_manual(a, {"name": "Reply", "due": T.isoformat(), "note": "n"}))
    before, other = ok(api.client(a)), ok(api.client(b))
    d = ok(api.delete_client(a))
    bad(api.client(a), "no longer")
    bad(api.set_filing(a, m["filing"]["key"], {"note": "x"}), "no longer")
    bad(api.undo(m["undo"]))   # its client is gone
    st = api._data()
    assert not any(st.rows(t, client_id=a) for t in ("client_match", "filings_state", "client_events", "client_manual", "client_agm"))
    st.close()
    assert ok(api.client(b)) == other
    ok(api.undo(d["undo"]))
    assert ok(api.client(a)) == before
    d = ok(api.delete_client(a))
    c = client(api, "Gamma Pvt Ltd")
    assert c not in (a, b)   # an id is never used again
    n = ok(api.save_client({"name": "Delta Pvt Ltd", "type": "opc"}))
    ok(api.add_manual(n["client"]["id"], {"name": "x", "due": T.isoformat()}))
    bad(api.undo(n["undo"]), "changed since")
    ok(api.undo(d["undo"]))


def test_options():
    api = make_api()
    o = ok(api.client_options())
    assert [t["key"] for t in o["types"]] == ["private", "public", "listed", "opc", "llp", "partnership", "proprietor", "trust", "other"]
    facts = {f["key"]: f for f in o["facts"]}
    assert set(cl.FACT_KEYS) | {"gst_scheme"} == set(facts) and facts["gst_scheme"]["types"] == [] and "llp" in facts["gst"]["types"]
    assert o["areas"] and o["schemes"] and "opc" not in o["agmTypes"]


def test_manual_date():
    api = make_api()
    a = client(api)
    bad(api.add_manual(a, {"name": " ", "due": T.isoformat()}), "what is due")
    bad(api.add_manual(a, {"name": "x", "due": ""}), "due date")
    f = ok(api.add_manual(a, {"name": "Reply", "due": T.isoformat()}))
    ok(api.undo(f["undo"]))
    assert not [x for x in ok(api.client(a))["filings"] if x["manual"]]
    f = ok(api.add_manual(a, {"name": "Reply", "due": T.isoformat(), "note": "n"}))["filing"]
    d = ok(api.delete_manual(a, f["key"]))
    bad(api.delete_manual(a, f["key"]), "no longer")
    ok(api.undo(d["undo"]))
    assert [x["note"] for x in ok(api.client(a))["filings"] if x["manual"]] == ["n"]


# ---------------------------------------------------------------- import

def test_import_csv():
    api = make_api()
    client(api, "Alpha Tools Private Limited")
    p = Path(tempfile.mkdtemp()) / "list.csv"
    p.write_text("My clients;;;;\nName;Type;GST;Date of incorporation;PF;CIN\nAlpha Tools Pvt. Ltd.;Private;yes;;;\nBeta Ltd;Unlisted public;Y;15/08/2019;perhaps;123\n"
                 "Gamma;Pvt;;31-02-2020;;\nbeta limited;Listed;;;;\n;LLP;Yes;;;\nDelta;Something;;;;\nEpsilon LLP;LLP;No;5 May 2020;n;AAB-1234\n;;;;;\n", encoding="utf-8-sig")
    api._window = Dialogs((str(p),))
    r = ok(api.import_clients_pick())
    rows = {x["line"]: x for x in r["rows"]}
    assert list(rows) == [3, 4, 5, 6, 7, 8, 9]
    assert rows[3]["duplicate"] and not rows[3]["canAdd"] and rows[6]["duplicate"]
    b = rows[4]
    assert b["data"]["type"] == "public" and b["data"]["incorporated"] == "2019-08-15" and b["data"]["cin"] == "" and b["data"]["facts"]["gst"] == "yes" and len(b["problems"]) == 2
    assert rows[5]["data"]["type"] == "private" and "31-02-2020" in rows[5]["problems"][0] and rows[5]["canAdd"]
    assert not rows[7]["canAdd"] and "name" in rows[7]["problems"][0] and not rows[8]["canAdd"] and "Something" in rows[8]["problems"][0] and len(rows[8]["problems"]) == 1
    assert rows[9]["problems"] == [] and rows[9]["data"]["facts"]["pf"] == "no"
    bad(api.import_clients(r["token"], []), "tick")
    bad(api.import_clients(r["token"], [1, 0]), "already")
    assert len(ok(api.clients())["clients"]) == 1     # all or nothing
    got = ok(api.import_clients(r["token"], [1, 2, 6, 6, 99]))
    assert got["added"] == 3 and {c["name"] for c in ok(api.clients())["clients"]} == {"Alpha Tools Private Limited", "Beta Ltd", "Gamma", "Epsilon LLP"}
    bad(api.import_clients(r["token"], [1]), "again")
    ok(api.undo(got["undo"]))
    assert len(ok(api.clients())["clients"]) == 1
    api._window = Dialogs(None)
    assert ok(api.import_clients_pick()) == {"ok": True, "cancelled": True}


def test_import_files():
    folder = Path(tempfile.mkdtemp())
    for name, data, words in (("a.csv", b"Party,Kind\nx,y\n", "Name"), ("b.csv", b"Name,Type\n", "no clients"), ("c.xlsx", b"not a workbook", "can't be read"),
                              ("d.xls", b"x", ".xlsx"), ("e.csv", b"", "Name")):
        (folder / name).write_bytes(data)
        try:
            cl.read_import(folder / name, [])
            raise AssertionError(name)
        except cl.Problem as e:
            assert words in str(e), (name, str(e))
    (folder / "f.csv").write_bytes("Client Name\tConstitution\nसुधा ट्रेडर्स\tProprietorship\n".encode("utf-16"))
    r = cl.read_import(folder / "f.csv", [])
    assert r[0]["data"]["name"] == "सुधा ट्रेडर्स" and r[0]["data"]["type"] == "proprietor"
    for text, want in {"Unlisted": None, "Public (unlisted)": "public", "Listed public company": "listed", "Private Limited": "private", "OPC Pvt Ltd": "opc", "LLP": "llp",
                       "Partnership firm": "partnership", "Not listed": None, "HUF": "other", "Trust": "trust"}.items():
        assert cl._type(text) == want, text


def test_template_comes_back():
    from openpyxl import load_workbook
    p = Path(tempfile.mkdtemp()) / "t.xlsx"
    api = make_api()
    api._window = Dialogs(str(p.with_suffix("")))
    assert ok(api.client_template())["path"] == str(p)
    wb = load_workbook(p)
    ws = wb["Clients"]
    heads = [c.value for c in ws[1]]
    assert all(cl._HEAD.get(h.casefold()) for h in heads), [h for h in heads if not cl._HEAD.get(h.casefold())]
    assert len({cl._HEAD[h.casefold()] for h in heads}) == len(heads)
    row = {"Name": "Astra Ltd", "Type": "Listed", "Incorporation date": date(2010, 4, 5), "GST": "Yes", "GST returns": "Quarterly (QRMP)", "Watch terms": "BRSR, export",
           "MSME dues over 45 days": "No", "Deposits or loans": "Yes", "Notes": "x"}
    for h, v in row.items():
        ws.cell(2, heads.index(h) + 1, v)
    wb.save(p)
    got = cl.read_import(p, [])
    d = got[0]["data"]
    assert len(got) == 1 and got[0]["problems"] == [] and d["incorporated"] == "2010-04-05" and d["gst_scheme"] == "qrmp" and d["watch"] == ["BRSR", "export"]
    assert d["facts"]["has_msme_dues"] is False and d["facts"]["has_deposits_or_loans"] is True and d["facts"]["tds"] is None


# ---------------------------------------------------------------- updates

def matched(api, cid) -> dict[str, str]:
    return {u["uid"]: u["why"] for u in ok(api.client(cid))["updates"]}


def test_matching_says_why():
    api = with_updates()
    a = client(api, "Astra Components Ltd", "listed", gst="yes")
    k = ok(api.save_client({"name": "Kaveri Finserv Pvt Ltd", "type": "private", "facts": {"nbfc": "yes", "gst": "no"}}))["client"]["id"]
    m = ok(api.save_client({"name": "Meera LLP", "type": "llp", "industry": "Textile exports", "watch": ["RoDTEP"], "facts": {"pf": "yes"}}))["client"]["id"]
    plain = client(api, "Plain Pvt Ltd")
    assert matched(api, a) == {SEBI.uid: "Listed company", GST.uid: "Registered for GST"}   # not the one from 200 days ago
    assert matched(api, k) == {NBFC.uid: "NBFC", RAID.uid: "Names this client, NBFC"}
    assert matched(api, m) == {TEXTILE.uid: 'Mentions "RoDTEP", Industry: textile', PF.uid: "Registered for PF"}
    assert matched(api, plain) == {}
    assert {c["name"]: c["toConfirm"] for c in ok(api.clients())["clients"]} == {"Astra Components Ltd": 2, "Kaveri Finserv Pvt Ltd": 2, "Meera LLP": 2, "Plain Pvt Ltd": 0}
    r = ok(api.update_clients(GST.uid))
    assert [(c["name"], c["state"]) for c in r["clients"]] == [("Astra Components Ltd", "")] and len(r["others"]) == 3
    y, n = ok(api.match(a, GST.uid, "yes")), ok(api.match(a, SEBI.uid, "no"))
    ok(api.match(plain, GST.uid, "yes"))
    assert list(matched(api, a)) == [GST.uid] and matched(api, plain) == {GST.uid: "Added by you"}
    r = ok(api.update_clients(SEBI.uid))
    assert [(c["name"], c["state"]) for c in r["clients"]] == [("Astra Components Ltd", "no")]
    h = ok(api.home())
    on = {u["uid"]: [c["name"] for c in u["clients"]] for u in h["updates"]}
    assert on[GST.uid] == ["Astra Components Ltd", "Plain Pvt Ltd"] and on[SEBI.uid] == [] and on[RAID.uid] == ["Kaveri Finserv Pvt Ltd"]
    assert h["counts"]["forClients"] == 5 and h["updates"][0]["clients"]
    ok(api.undo(n["undo"]))
    ok(api.undo(y["undo"]))
    assert set(matched(api, a)) == {SEBI.uid, GST.uid}
    bad(api.match(a, "nope", "yes"), "no longer")
    bad(api.match(a, GST.uid, "maybe"))
    ok(api.save_client({"id": a, "type": "private"}))
    assert SEBI.uid not in matched(api, a)     # the profile changed, so did the matches


def test_name_as_a_term():
    assert cl.name_term("M/s. Kaveri Finserv Pvt. Ltd.") == "Kaveri Finserv" and cl.name_term("Astra Ltd") == "" and cl.name_term("A B Pvt Ltd") == ""
    assert cl.same_name("M/s Alpha & Co. Private Limited") == cl.same_name("ALPHA AND CO PVT LTD") != cl.same_name("Alpha and Co LLP")


def test_extension():
    new = f"{T.year + 2}-01-31"
    api = with_updates()
    a, b = client(api, "Astra Ltd", "listed", gst="yes"), client(api, "Beta Pvt Ltd", gst="yes")
    r = ok(api.extension_candidates(GST.uid))
    assert r["newDate"] == new and {f["clientId"] for f in r["filings"]} == {a, b} and {f["ruleId"] for f in r["filings"]} == {"gstr9"}
    assert ok(api.extension_candidates(SEBI.uid))["filings"] == []
    assert not any(f["moved"] for f in r["filings"])                         # looking changes nothing
    f = r["filings"][0]
    bad(api.apply_extension(GST.uid, [], new), "tick")
    bad(api.apply_extension(GST.uid, [{"clientId": a, "key": f["key"]}], f["due"]), "later")
    res = ok(api.apply_extension(GST.uid, [{"clientId": a, "key": f["key"]}], new))
    got = {c: next(x for x in api._engine().window(date(2020, 1, 1), date(T.year + 6, 1, 1), {c}) if x["key"] == f["key"]) for c in (a, b)}
    assert res["changed"] == 1 and got[a]["due"] == new and got[a]["moved"] and got[a]["movedBy"] == GST.uid and got[a]["origDue"] == f["due"] and not got[b]["moved"]
    ok(api.undo(res["undo"]))
    ok(api.set_filing(b, f["key"], {"state": "filed"}))
    bad(api.apply_extension(GST.uid, [{"clientId": a, "key": f["key"]}, {"clientId": b, "key": f["key"]}], new), "no longer open")
    assert not api._engine().one(a, f["key"])["moved"]


# ---------------------------------------------------------------- client digest

def png(w=40, h=20) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), "navy").save(b, "PNG")
    return b.getvalue()


def text_of(path) -> str:
    from pypdf import PdfReader
    return " ".join(" ".join(p.extract_text() for p in PdfReader(str(path)).pages).split())


def raw_text(path) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() for p in PdfReader(str(path)).pages)


def test_digest():
    api = with_updates()
    a = ok(api.save_client({"name": "Astra Components Ltd", "type": "listed", "owner": "Asha", "notes": "Secret plan", "facts": {"gst": "yes", "tds": "yes"}, "gst_scheme": "monthly"}))["client"]["id"]
    k = ok(api.save_client({"name": "Kaveri Finserv Pvt Ltd", "type": "private", "watch": ["related party"], "facts": {"nbfc": "yes"}}))["client"]["id"]
    ok(api.save_client({"id": a, "watch": ["KYC lapses"]}))      # matches the notice that names the other client
    ok(api.match(a, GST.uid, "yes"))
    ok(api.match(a, PF.uid, "no"))
    api.save_meta(GST.uid, None, "Ravi", "Team only")
    due = next(f for f in ok(api.client(a))["filings"] if f["ruleId"] == "g3b" and f["daysLeft"] >= 0)
    ok(api.set_filing(a, due["key"], {"note": "Private note"}))
    since, until = (T - timedelta(days=30)).isoformat(), T.isoformat()
    p = ok(api.client_digest_preview(a, since, until, "Dear all"))
    assert [i["uid"] for g in p["affects"] for i in g["items"]] == [GST.uid] and [i["uid"] for g in p["mayAffect"] for i in g["items"]] == [SEBI.uid]
    assert p["leftOut"] == 1 and "Kaveri" not in json.dumps(p) and sum(len(t["items"]) for t in p["topics"]) == 2 and p["filings"]
    assert not any(w in json.dumps(p) for w in ("Asha", "Ravi", "Team only", "Private note", "Secret plan"))
    ok(api.save_firm({"name": "Sample & Associates", "address": "Test Road", "logo": "data:image/png;base64," + base64.b64encode(png()).decode()}))
    out = Path(tempfile.mkdtemp())
    api._window = Dialogs(str(out / "one"))
    r = ok(api.make_client_digest([a], since, until, "Dear all"))
    t = text_of(r["files"][0])
    assert r["files"] == [str(out / "one.pdf")] and all(w in t for w in ("Astra Components Ltd", "Sample & Associates", "Dear all", "Affects you", "May affect you", "GSTR-9C", "What is due next"))
    assert not any(w in t for w in ("Kaveri", "Asha", "Ravi", "Team only", "Private note", "Secret plan"))
    api._window = Dialogs((str(out),))
    one, two = ok(api.make_client_digest([a, k], since, until, "")), ok(api.make_client_digest([a, k], since, until, ""))
    assert len({*one["files"], *two["files"]}) == 4 and all(Path(f).exists() for f in one["files"])    # never replaces a file unasked
    assert "Astra" not in text_of(one["files"][1])
    api._window = Dialogs(None)
    assert ok(api.make_client_digest([a], since, until, ""))["cancelled"]
    bad(api.client_digest_preview(a, until, since), "after the end")
    bad(api.client_digest_preview(99, since, until), "no longer")
    bad(api.make_client_digest([], since, until, ""), "client")
    assert file_name('A/B: "C" <D>', T, T).startswith("A B C D - updates") and file_name("...", T, T).startswith("Client - ")


def test_firm():
    api = make_api()
    assert ok(api.firm()) == {"ok": True, "name": "", "address": "", "logo": ""}
    p = Path(tempfile.mkdtemp()) / "logo.png"
    p.write_bytes(png(3000, 1000))
    api._window = Dialogs((str(p),))
    logo = ok(api.pick_logo())["logo"]
    from PIL import Image
    assert Image.open(io.BytesIO(base64.b64decode(logo.split(",")[1]))).size == (600, 200) and ok(api.firm())["logo"] == ""
    ok(api.save_firm({"name": "F", "address": "a\r\nb", "logo": logo}))
    ok(api.save_firm({"name": "G"}))
    assert ok(api.firm())["name"] == "G" and ok(api.firm())["address"] == "a\nb" and ok(api.firm())["logo"].startswith("data:image/png")
    p.write_bytes(b"<svg/>")
    bad(api.pick_logo(), "picture")
    bad(api.save_firm({"logo": "data:text/html;base64,PGI+"}), "logo")
    ok(api.save_firm({"logo": ""}))
    assert ok(api.firm())["logo"] == ""


# ---------------------------------------------------------------- the rest

def test_palette():
    api = with_updates()
    a = client(api, "Astra Components Ltd", "listed", gst="yes", gst_scheme="monthly")
    kinds = lambda q: [h["kind"] for h in ok(api.palette(q))["hits"]]  # noqa: E731
    assert set(kinds("")) == {"screen"} and kinds("settin") == ["screen"] and kinds("zzz") == []
    h = ok(api.palette("astra g3b"))["hits"]
    assert h and all(x["kind"] == "filing" and x["clientId"] == a and x["key"].startswith("g3b|") and x["due"] for x in h)
    assert ok(api.palette("astra"))["hits"][0] == {"kind": "client", "id": a, "title": "Astra Components Ltd", "sub": "Listed company"}
    assert "update" in kinds("GSTR9C") and "event" in kinds("director")


def test_errors_are_sentences():
    api = make_api()
    api._window = None
    for r in (api.backup(), api.set_filings([{"nope": 1}], {"state": "open"}), api.save_client(None), api.undo(None), api.set_filing("1", "x", {}), api.client("1")):
        bad(r)


def test_page_can_call_everything():
    """pywebview passes positional arguments by the signature it reads, so the wrapped calls must show theirs."""
    want = "home clients client save_client delete_client undo client_options import_clients_pick import_clients client_template filings set_filing set_filings add_manual " \
           "events preview_event add_event edit_event delete_event set_agm match extension_candidates extension_offers client_names apply_extension client_digest_preview make_client_digest firm save_firm " \
           "pick_logo backup restore_pick restore palette update_clients skip_welcome delete_manual whose set_whose import_clients_columns questions set_facts " \
           "set_owner add_events pending_text filing"
    api = make_api()
    for n in want.split():
        assert callable(getattr(api, n)) and "a" not in inspect.signature(getattr(api, n)).parameters, n
    assert list(inspect.signature(api.set_filing).parameters) == ["client_id", "key", "change"]
    assert webview.FileDialog.SAVE is not None and clientapi and test_filings and form and rule


# ---------------------------------------------------------------- more on names, matching and practice

def test_short_names_are_kept_apart():
    n = cl.names_client
    assert n("Infosys Ltd", "Penalty on Infosys Limited under regulation 30") and n("TCS Limited", "TCS Ltd. fined") and n("M/s Tata Sons (P) Ltd", "Order against TATA SONS")
    assert not n("TCS Limited", "Rates of TCS under the Income-tax Act") and not n("Sun Ltd", "Sunset clause") and not n("Bright Ltd", "a bright future") and not n("Capital Ltd", "Capital gains")
    api = with_updates(item(1, "Adjudication order in the matter of Infosys Limited: LODR and listed entities"))
    a = client(api, "Astra Components Ltd", "listed")
    client(api, "Infosys Ltd", "listed")
    p = ok(api.client_digest_preview(a, (T - timedelta(days=30)).isoformat(), T.isoformat()))
    assert p["leftOut"] == 1 and "Infosys" not in json.dumps(p)


def test_types_from_a_list():
    for text, want in {"Private trust": "trust", "Private Limited": "private", "Non-listed public": "public", "Non listed public company": "public", "Not listed public": "public",
                       "Unlisted private": "private", "Listed": "listed", "Public limited, listed": "listed", "Public charitable trust": "trust"}.items():
        assert cl._type(text) == want, (text, cl._type(text))


def test_undo_does_not_make_twins():
    api = make_api()
    a = client(api, "Alpha Pvt Ltd")
    d = ok(api.delete_client(a))
    n = client(api, "Alpha Private Limited")
    bad(api.undo(d["undo"]), "already a client")
    ok(api.delete_client(n))
    ok(api.undo(d["undo"]))
    r = ok(api.save_client({"id": a, "name": "Beta Pvt Ltd"}))
    client(api, "Alpha Pvt Ltd")
    bad(api.undo(r["undo"]), "already a client")


def test_dropped_update_stays_out_of_other_digests():
    """An update marked Not relevant is printed only for the client it was confirmed for."""
    api = with_updates()
    a, b = client(api, "Astra Components Ltd", gst="yes"), client(api, "Beta Tools Pvt Ltd", gst="yes")
    ok(api.match(a, GST.uid, "yes"))
    api.save_meta(GST.uid, "Not relevant", None, None)
    got = api._digests([a, b], (T - timedelta(days=30)).isoformat(), T.isoformat(), "")[0]
    assert [c["counts"]["affects"] + c["counts"]["mayAffect"] for c in got] == [1, 0]


def test_industry_needs_all_its_words():
    m = lambda industry: [w for w, rx in cl._industry_terms(industry) if all(p.search("Guidelines on real assets for textile units") for p in rx)]  # noqa: E731
    assert m("Real estate") == [] and m("Textile exports, software services") == ["textile"] and m("Manufacturing of parts") == []


def test_matching_is_redone_only_for_who_changed():
    api = with_updates()
    a = client(api, "Astra Components Ltd", gst="yes")
    client(api, "Beta Tools Pvt Ltd", gst="yes")
    ok(api.clients())
    real, seen = cl.match_updates, []
    cl.match_updates = lambda rows, clients, *k: seen.append([c["name"] for c in clients]) or real(rows, clients, *k)
    try:
        ok(api.save_client({"id": a, "notes": "x"}))
        ok(api.clients())
        assert seen == []
        ok(api.save_client({"id": a, "facts": {"gst": "no"}}))
        assert GST.uid not in matched(api, a) and seen == [["Astra Components Ltd"]]
    finally:
        cl.match_updates = real


def test_own_dates_are_not_printed():
    api = with_updates()
    a = client(api, "Astra Components Ltd", gst="yes")
    ok(api.add_manual(a, {"name": "Call Ravi about unpaid fees", "due": (T + timedelta(days=3)).isoformat()}))
    p = ok(api.client_digest_preview(a, T.isoformat(), T.isoformat()))
    assert p["ownLeftOut"] == 1 and "Ravi" not in json.dumps(p)


def test_practice_sets_the_order():
    from notified import compliance
    api, was = make_api(), clientapi.book
    clientapi.book = compliance.book
    first = lambda: (ok(api.client_options())["areas"][0], ok(api.events())["events"][0]["forms"][0]["area"], api.bootstrap()["areas"][0])  # noqa: E731
    assert first() == ("GST", "GST", "GST")
    api.set_setting("practice", "cs")
    n = len(ok(api.events())["events"])
    assert first() == ("MCA", "MCA", "MCA") and n == len(compliance.book().events) and set(ok(api.client_options())["areas"]) == set(compliance.AREAS)
    api.set_setting("practice", "nonsense")
    api.set_setting("palette", "nonsense")
    assert api.bootstrap()["settings"]["practice"] == "cs" and api.bootstrap()["settings"]["palette"] == "ink"
    api.set_setting("palette", "paper")
    a = client(api, "Alpha Tools Pvt Ltd")
    assert api._digests([a], T.isoformat(), T.isoformat(), "")[0][0]["theme"] == "paper"
    clientapi.book = was


def test_search_puts_the_obvious_first():
    from notified import compliance
    api, was = make_api(), clientapi.book
    clientapi.book = compliance.book
    client(api, "Alpha Tools Pvt Ltd")
    hits = ok(api.palette("agm"))["hits"]
    assert [h["title"] for h in hits if h["kind"] == "event"][0] == "AGM held"
    assert any(h["kind"] == "filing" and "Alpha" in h["sub"] for h in ok(api.palette("alpha advance"))["hits"])
    clientapi.book = was


def rows(api, table, client_id):
    st = api._data()
    try:
        return st.rows(table, client_id=client_id)
    finally:
        st.close()


def test_several_updates_are_answered_together_or_not_at_all():
    api = with_updates()
    a = client(api, "Astra Components Ltd", gst="yes")
    count = lambda: len(rows(api, "client_match", a))  # noqa: E731
    bad(api.match(a, [GST.uid, "nope"], "no"), "no longer")
    assert count() == 0
    r = ok(api.match(a, [GST.uid, SEBI.uid], "no"))
    assert count() == 2
    ok(api.undo(r["undo"]))
    assert count() == 0
    bad(api.match(a, [], "no"), "no longer")


def test_an_update_for_several_clients():
    api = with_updates()
    a, b, c = client(api, "Astra Components Ltd", gst="yes"), client(api, "Beta Pvt Ltd", gst="yes"), client(api, "Gamma LLP", "llp", gst="no")
    ok(api.save_firm({"name": "Rao and Co"}))
    waits = {u["uid"]: [x["id"] for x in u["clients"]] for u in ok(api.to_confirm([a, b, c]))["updates"]}
    assert waits[GST.uid] == [a, b] and sum(a in v for v in waits.values()) == next(x["toConfirm"] for x in ok(api.clients())["clients"] if x["id"] == a)
    assert ok(api.to_confirm([]))["updates"] == []
    r = ok(api.match_many([{"clientId": i, "uid": GST.uid, "state": "yes"} for i in (a, b, c)]))
    got = {x["id"]: x for x in ok(api.update_clients(GST.uid))["clients"]}
    assert {i: x["state"] for i, x in got.items()} == {a: "yes", b: "yes", c: "yes"} and got[c]["byHand"] and not got[a]["byHand"] and got[a]["told"] == ""
    assert GST.uid not in {u["uid"] for u in ok(api.to_confirm([a, b, c]))["updates"]}
    texts = ok(api.update_text(GST.uid, [a, c]))["texts"]
    assert [x["clientId"] for x in texts] == [a, c] and GST.title in texts[0]["text"] and "may concern Astra Components Ltd" in texts[0]["text"] and "Gamma" not in texts[0]["text"] and texts[0]["text"].endswith("Rao and Co")
    link = "https://example.gov.in/ABCDE1234F/27ABCDE1234F1Z5.pdf"   # a link that looks like it holds a PAN still opens
    real, api._catalog = api._catalog, lambda st: (lambda cat: setattr(cat, "member", {GST.uid: {**cat.member[GST.uid], "url": link}}) or cat)(real(st))
    assert link in ok(api.update_text(GST.uid, [a]))["texts"][0]["text"]
    api._catalog = real
    told = ok(api.set_told([a, c], GST.uid))
    assert {x["id"]: x["told"] for x in ok(api.update_clients(GST.uid))["clients"]} == {a: T.isoformat(), b: "", c: T.isoformat()}
    ok(api.undo(told["undo"]))
    ok(api.undo(r["undo"]))
    assert rows(api, "client_told", a) == rows(api, "client_match", a) == []
    bad(api.match_many([]), "no longer")
    bad(api.match_many([{}]), "affects")
    bad(api.match_many([{"clientId": 99, "uid": GST.uid, "state": "yes"}]), "no longer")
    assert rows(api, "client_match", a) == []
    bad(api.update_text("nope", [a]), "no longer")
    bad(api.update_text(GST.uid, []), "Tick")
    bad(api.set_told([], GST.uid), "Tick")


def test_a_digest_of_what_is_certain():
    api = with_updates()
    a = client(api, "Astra Components Ltd", gst="yes")
    since, until = (T - timedelta(days=30)).isoformat(), T.isoformat()
    n = lambda *more: ok(api.client_digest_preview(a, since, until, "", *more))["counts"]  # noqa: E731
    assert n()["mayAffect"] and n(True) == {**n(), "mayAffect": 0}
    ok(api.match(a, GST.uid, "yes"))
    assert n(True)["affects"] == 1 and n(True)["mayAffect"] == 0
    api._window = Dialogs(str(Path(tempfile.mkdtemp()) / "one.pdf"))
    assert ok(api.make_client_digest([a], since, until, "", True))["made"] == [{"id": a, "name": "Astra Components Ltd"}]
    sent = lambda: ok(api.clients())["clients"][0]["digestSent"]  # noqa: E731
    assert sent() == ""
    ok(api.set_told([a], f"digest:{since}:{until}"))
    assert sent() == T.isoformat()
    ok(api.set_told([a], f"digest:{since}:{until}", False))
    assert sent() == ""


def test_what_goes_with_a_deleted_client_is_counted():
    api = make_api()
    a, b = client(api, "Alpha Tools Pvt Ltd"), client(api, "Beta Foods Pvt Ltd")
    got = lambda c: {k: ok(api.client_record(c))[k] for k in ("filed", "events", "dates")}  # noqa: E731
    ok(api.add_manual(a, {"name": "Reply to a notice", "due": (T + timedelta(days=5)).isoformat()}))
    assert got(a) == {"filed": 0, "events": 0, "dates": 1} and got(b) == {"filed": 0, "events": 0, "dates": 0}
    ok(api.set_filing(a, f"manual:{rows(api, 'client_manual', a)[0]['id']}", {"state": "filed", "filedOn": T.isoformat()}))
    assert got(a)["filed"] == 1 and got(b)["filed"] == 0


def test_names_in_other_spellings():
    """An update that names another client never reaches this one's digest, however either name is written."""
    n = cl.names_client
    for name, title in (("3M Ltd", "RBI imposes monetary penalty on 3M Ltd"), ("eMudhra Limited", "CERT-In note on eMudhra Limited breach"), ("Sharma & Co", "Order in the matter of Sharma and Co"),
                        ("L&T Finance Limited", "Order against L and T Finance Limited"), ("L and T Finance Ltd", "Order against L & T Finance"), ("boAt Limited", "GST notice to boAt Limited"),
                        ("Jindal Steel and Power Ltd", "Order in case of Jindal Steel & Power Ltd."), ("श्री गणेश ट्रेडर्स", "श्री गणेश ट्रेडर्स पर जुर्माना"), ("Muller Pumps Ltd", "SEBI fines Müller Pumps Ltd"), ("ONGC", "Penalty on ONGC")):
        assert n(name, title), (name, title)
    for name, title in (("Reliance", "SA 600 and reliance on other auditors"), ("Vision LLP", "a vision for 2047"), ("2026 Ltd", "Finance Act, 2026"), ("Capital Ltd", "Capital gains")):
        assert not n(name, title), (name, title)


def test_import_says_which_row_is_repeated():
    api = make_api()
    client(api, "Old Friend Pvt Ltd")
    p = Path(tempfile.mkdtemp()) / "list.csv"
    p.write_text("Name,Type\n%s,Private\nNew One Ltd,Private\nNEW ONE LIMITED,Private\nOld Friend Private Limited,Private\n" % ("Long " * 60 + "New One Ltd"), encoding="utf-8")
    api._window = Dialogs((str(p),))
    rows = ok(api.import_clients_pick())["rows"]
    assert [(r["line"], r["duplicate"], r["repeats"], r["canAdd"]) for r in rows[-3:]] == [(3, False, 0, True), (4, True, 3, False), (5, True, 0, False)], rows


def test_digest_message_and_address():
    """The suggested message promises only what is printed, open questions are reported, and an address keeps its lines."""
    api = with_updates(OLD)
    since, until = (T - timedelta(days=30)).isoformat(), T.isoformat()
    clientapi.book = compliance.book
    try:
        a = ok(api.save_client({"name": "Quiet Trust", "type": "other"}))["client"]["id"]
        std = clientdigest.DEFAULT_MESSAGE
        assert std in (Path(cl.__file__).parent / "web" / "panels.js").read_text(encoding="utf-8")
        p = ok(api.client_digest_preview(a, since, until, std))
        assert not p["affects"] and p["toAsk"] and "updates" not in p["message"] and ("coming up" in p["message"]) == bool(p["filings"]), p["message"]
        assert ok(api.client_digest_preview(a, since, until, "My own words"))["message"] == "My own words"
        assert clientdigest._message(std, True, True) == std and "coming up" not in clientdigest._message(std, True, False) and clientdigest._message(std, False, False) == ""
        out = Path(tempfile.mkdtemp())
        for text, want in (("12 MG Road, Pune 411001\n+91 20 5555 0000", "12 MG Road, Pune 411001\n+91 20 5555 0000"), ("12 MG Road\nPune\n020 5555", "12 MG Road, Pune, 020 5555")):
            ok(api.save_firm({"name": "F", "address": text}))
            api._window = Dialogs(str(out / "a.pdf"))
            assert want in raw_text(ok(api.make_client_digest([a], since, until, ""))["files"][0])
    finally:
        clientapi.book = lambda: test_filings.BOOK


def test_palette_finds_more():
    api = test_filings.shipped_api()
    a = client(api, "Astra Components Ltd", gst="yes", gst_scheme="monthly")
    f = next(f for f in ok(api.client(a))["filings"] if f["ruleId"] == "gstr3b_monthly")
    ok(api.set_filing(a, f["key"], {"state": "filed", "ack": "AA2712261234567"}))
    hits = ok(api.palette("aa27122612"))["hits"]
    assert [(h["kind"], h.get("key")) for h in hits] == [("filing", f["key"])]
    events = lambda q: [h["id"] for h in ok(api.palette(q))["hits"] if h["kind"] == "event"]  # noqa: E731
    assert "it_notice" in events("scrutiny") and "it_return_notice" in events("143(1)") and "it_return_notice" in events("intimation")
    assert not any("resigned" in e for e in events("ESI")) and "director_resigned" in events("resign")
    clientapi.book = lambda: test_filings.BOOK


def test_calls_that_do_the_work_once():
    api = with_updates()
    a, b = client(api, "Astra Ltd", "listed", gst="yes"), client(api, "Beta Pvt Ltd", gst="yes")
    # several updates at once: what each gives alone, without the long texts
    many = ok(api.extension_offers([GST.uid, "gone", SEBI.uid]))["offers"]
    assert [o["uid"] for o in many] == [GST.uid, SEBI.uid] and {f["clientId"] for f in many[0]["filings"]} == {a, b} and ok(api.extension_offers([]))["offers"] == []
    for o in many:
        alone = ok(api.extension_candidates(o["uid"]))
        assert {**alone, "filings": clientapi._brief(alone["filings"])} == {"ok": True, **o}
    bad(api.extension_candidates("gone"), "no longer")
    names = ok(api.client_names())["clients"]
    assert names == [{k: c[k] for k in ("id", "name", "type", "owner")} for c in ok(api.clients())["clients"]] and [c["id"] for c in names] == [a, b]
    # which clients a title names is looked up once for all digests of one go
    k = client(api, "Kaveri Finserv Pvt Ltd")
    ok(api.save_client({"id": a, "watch": ["KYC lapses"]}))
    since, until = (T - timedelta(days=30)).isoformat(), T.isoformat()
    together = api._digests([a, b, k], since, until, "")[0]
    assert together == [api._digests([c], since, until, "")[0][0] for c in (a, b, k)] and together[0]["leftOut"] == 1 and together[2]["leftOut"] == 0


# ---------------------------------------------------------------- a list from an office, and many clients at once

def gstin(first14: str) -> str:
    return next(first14 + c for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" if cl.gstin_ok(first14 + c))


def picked(api, text: str) -> dict:
    p = Path(tempfile.mkdtemp()) / "list.csv"
    p.write_text(text, encoding="utf-8")
    api._window = Dialogs((str(p),))
    return ok(api.import_clients_pick())


def test_import_an_offices_own_list():
    api, good = make_api(), gstin("27AAKFM1234C1Z")
    r = picked(api, f"Name of Assessee,GST No.,PAN No.,Staff,Mobile\nMeera Textiles LLP,{good},,Asha,98\nKaveri Foods Pvt. Ltd.,27AAKFM1234C1ZX,AABCK4321D,Ravi,98\n"
                    f"Astra Ltd,,,Asha,\nSuresh Rao,,ABCPR1111K,,\nOrchid (OPC) Pvt Ltd,{good},AABCK4321D,,\n")
    assert not r["needsColumns"] and [(c["heading"], c["use"]) for c in r["columns"]] == [("Name of Assessee", "name"), ("GST No.", "gstin"), ("PAN No.", "pan"), ("Staff", "owner"), ("Mobile", "")]
    a, b, c, d, e = r["rows"]
    assert a["data"]["type"] == "llp" and a["typeFrom"] == "name" and a["data"]["gstin"] == [good] and a["data"]["pan"] == "AAKFM1234C" and a["data"]["facts"]["gst"] == "yes" and a["canAdd"]
    assert b["data"]["type"] == "private" and b["data"]["gstin"] == [] and "27AAKFM1234C1ZX" in b["problems"][0] and b["data"]["pan"] == "AABCK4321D" and b["canAdd"]
    assert not c["canAdd"] and c["needsType"] and d["data"]["type"] == "proprietor" and d["typeFrom"] == "PAN"
    assert e["data"]["type"] == "opc" and e["data"]["gstin"] == [] and e["data"]["pan"] == "" and "don't belong together" in e["problems"][0]
    bad(api.import_clients(r["token"], [0, 2]), "kind of client")
    got = ok(api.import_clients(r["token"], [0, 1, 2], {"2": "listed"}))
    assert got["added"] == 3 and {c["name"]: c["type"] for c in ok(api.clients())["clients"]} == {"Meera Textiles LLP": "llp", "Kaveri Foods Pvt. Ltd.": "private", "Astra Ltd": "listed"}


def test_import_when_no_column_is_called_name():
    api = make_api()
    r = picked(api, "Sl,Party,Kind\n1,Alpha Tools Pvt Ltd,Pvt\n2,Beta LLP,LLP\n")
    assert r["needsColumns"] and r["rows"] == [] and r["headings"] and [c["use"] for c in r["columns"]] == ["", "name", "type"] and r["columns"][1]["example"] == "Alpha Tools Pvt Ltd"
    assert {"name", "gstin", "pan", "owner"} <= {c["key"] for c in r["choices"]}
    bad(api.import_clients_columns(r["sheet"], [{"index": 2, "use": "type"}]), "names")
    bad(api.import_clients_columns(r["sheet"], [{"index": 1, "use": "name"}, {"index": 2, "use": "name"}]), "Two columns")
    bad(api.import_clients_columns(r["sheet"], [{"index": 1, "use": "nope"}]))
    bad(api.import_clients_columns("gone", [{"index": 1, "use": "name"}]), "again")
    got = ok(api.import_clients_columns(r["sheet"], [{"index": 1, "use": "name"}, {"index": 2, "use": "type"}]))
    assert [x["data"]["name"] for x in got["rows"]] == ["Alpha Tools Pvt Ltd", "Beta LLP"] and all(x["canAdd"] for x in got["rows"])
    assert ok(api.import_clients(got["token"], [0, 1]))["added"] == 2
    # no headings at all: the first row is a client
    r = picked(api, "1,Gamma Pvt Ltd,27\n2,Delta LLP,28\n")
    assert r["needsColumns"] and next(c for c in r["columns"] if c["use"] == "name")["index"] == 1
    got = ok(api.import_clients_columns(r["sheet"], [{"index": 1, "use": "name"}], r["headings"] and False))
    assert [x["data"]["name"] for x in got["rows"]] == ["Gamma Pvt Ltd", "Delta LLP"]


def test_questions_for_all_clients():
    api = test_filings.shipped_api()
    a, b, c = client(api, "Alpha Pvt Ltd"), client(api, "Beta LLP", "llp", gst="yes"), client(api, "Gamma Pvt Ltd", gst="no", tds="no", pf="no")
    q = ok(api.questions())
    by = {x["key"]: x for x in q["questions"]}
    assert q["clients"] == q["open"] == 3 and [x["id"] for x in by["gst"]["clients"]] == [a] and by["gst"]["answered"] == 2 and by["gst"]["decides"] and by["gst"]["area"] == "GST"
    assert [x["id"] for x in by["gst_scheme"]["clients"]] == [b] and by["gst_scheme"]["choices"][0] == {"value": "yes", "label": "Quarterly"} and "tds_salary" not in by
    keys = [x["key"] for x in q["questions"]]
    assert keys.index("gst") < keys.index("gst_scheme")
    # the same questions as on the list of clients
    assert {(x["id"], k) for x in ok(api.clients())["clients"] for k in x["toAsk"]} == {(who["id"], x["key"]) for x in q["questions"] for who in x["clients"]}
    before = ok(api.clients())["clients"]
    got = ok(api.set_facts([{"clientId": a, "key": "gst", "value": "yes"}, {"clientId": a, "key": "tds", "value": "no"}, {"clientId": b, "key": "gst_scheme", "value": "yes"}]))
    assert got["changed"] == 2 and ok(api.client(a))["client"]["facts"]["gst"] == "yes" and ok(api.client(b))["client"]["gst_scheme"] == "qrmp"
    assert "gst" not in {x["key"] for x in ok(api.questions())["questions"]}
    ok(api.undo(got["undo"]))
    now = ok(api.clients())["clients"]
    assert [{**x, "updated": 0} for x in now] == [{**x, "updated": 0} for x in before]
    for wrong in ([], [{"clientId": a, "key": "nope", "value": "yes"}], [{"clientId": a, "key": "gst", "value": "maybe"}], [{"clientId": a, "key": "gst", "value": "yes"}, {"clientId": 999, "key": "gst", "value": "yes"}]):
        bad(api.set_facts(wrong))
    assert ok(api.client(a))["client"]["facts"]["gst"] == "" and c
    bad(api.set_facts([{}]), "Answer yes, no or not sure.")
    # a recorded event with an open question
    ok(api.add_event(a, "director_appointed", T.isoformat(), {}))
    e = ok(api.questions())["events"]
    assert [(x["clientId"], x["key"]) for x in e] == [(a, "managerial")]
    ok(api.edit_event(e[0]["rowId"], e[0]["date"], {**e[0]["extra"], "managerial": True}))
    assert ok(api.questions())["events"] == []


def test_one_event_question_for_many_clients():
    api = test_filings.shipped_api()
    ids = [client(api, f"Client {n} Pvt Ltd") for n in range(4)]
    ok(api.add_events(ids, "director_appointed", T.isoformat(), {}))
    get = lambda: ok(api.questions())["events"]  # noqa: E731
    evs = get()
    assert len(evs) == 4 and evs[0]["decides"] and evs[0]["typeLabel"] == "Private limited company"
    r = ok(api.set_facts([{"clientId": e["clientId"], "rowId": e["rowId"], "key": e["key"], "value": "no" if n else "yes"} for n, e in enumerate(evs)] + [{"clientId": ids[0], "key": "gst", "value": "yes"}]))
    assert r["changed"] == 4 and get() == [] and ok(api.client(ids[0]))["events"][0]["extra"] == {"managerial": True} and ok(api.client(ids[1]))["events"][0]["extra"] == {"managerial": False}
    assert ok(api.client(ids[0]))["client"]["facts"]["gst"] == "yes"
    ok(api.undo(r["undo"]))
    assert get() == evs and ok(api.client(ids[0]))["client"]["facts"]["gst"] == ""
    for wrong in ({"key": "nope", "value": "yes"}, {"key": "managerial", "value": "x"}, {"rowId": 999, "key": "managerial", "value": "yes"}):
        bad(api.set_facts([{"clientId": ids[1], "rowId": evs[1]["rowId"], "key": "managerial", "value": "yes"}, {"clientId": ids[0], "rowId": evs[0]["rowId"], **wrong}]))
    assert get() == evs


def test_owner_and_event_for_several():
    api = test_filings.shipped_api()
    a, b, c, d = client(api, "Alpha Pvt Ltd"), client(api, "Beta Ltd", "listed"), client(api, "Gamma LLP", "llp"), client(api, "Delta Pvt Ltd")
    got = ok(api.set_owner([a, b, a], " Asha  Rao "))
    assert got["changed"] == 2 and ok(api.client(b))["client"]["owner"] == "Asha Rao" and ok(api.client(b))["filings"][0]["owner"] == "Asha Rao"
    ok(api.undo(got["undo"]))
    assert ok(api.client(b))["client"]["owner"] == ""
    bad(api.set_owner([], "x"), "Tick")
    bad(api.set_owner([a, 999], "x"))
    assert ok(api.client(a))["client"]["owner"] == ""
    on = T.isoformat()
    bad(api.add_events([a, c], "director_appointed", on), "Gamma LLP")
    assert ok(api.client(a))["events"] == []
    got = ok(api.add_events([a, b, d], "director_appointed", on, {"managerial": False}))
    assert got["added"] == 3 and ok(api.client(b))["events"][0]["eventId"] == "director_appointed_listed" and got["rows"][0]["toAsk"] == 0 and got["rows"][0]["filings"]
    bad(api.add_events([a], "director_appointed", on), "already")
    ok(api.undo(got["undo"]))
    assert not any(ok(api.client(i))["events"] for i in (a, b, d))
    agm = ok(api.add_events([a, d], "agm_held", on))
    assert len(ok(api.client(d))["events"]) == 1 and any(x["date"] == on for x in ok(api.client(d))["agm"])
    key = next(f["key"] for f in ok(api.client(d))["events"][0]["filings"])
    ok(api.set_filing(d, key, {"note": "sent"}))
    bad(api.undo(agm["undo"]), "changed since")


def test_whose_work():
    api = test_filings.shipped_api()
    a, b = client(api, "Alpha Pvt Ltd"), client(api, "Beta Pvt Ltd")
    ok(api.set_owner([a], "Asha"))
    ok(api.set_owner([b], "Ravi"))
    for i in (a, b):
        ok(api.add_manual(i, {"name": "Send it", "due": T.isoformat()}))
    h = ok(api.home())
    assert h["whose"] == "" and h["owners"] == ["Asha", "Ravi"] and {f["clientId"] for f in h["today"]} == {a, b}
    f = next(f for f in h["today"] if f["clientId"] == a)
    assert "steps" not in f and ok(api.filing(a, f["key"]))["filing"]["steps"] is not None
    bad(api.filing(a, "nope|x"))
    ok(api.set_whose("asha"))
    h = ok(api.home())
    assert h["whose"] == "Asha" and h["mine"] == 1 and h["counts"]["clients"] == 2 and {f["clientId"] for k in ("today", "week", "next", "overdue", "check") for f in h[k]} == {a}
    assert {f["clientId"] for s in h["strip"] for f in s["filings"]} == {a}
    ok(api.set_owner([a], "Meera"))   # nobody of that name any more: everyone's again
    assert ok(api.home())["whose"] == "" and ok(api.whose())["name"] == "" and ok(api.whose())["owners"] == ["Meera", "Ravi"]


def test_what_is_pending_for_a_client():
    api = test_filings.shipped_api()
    a = client(api, "Alpha Pvt Ltd")
    ok(api.save_firm({"name": "Rao and Co"}))
    ok(api.add_manual(a, {"name": "Lease papers", "due": T.isoformat(), "note": "private remark"}))
    ok(api.add_manual(a, {"name": "Old one", "due": (T - timedelta(days=3)).isoformat()}))
    r = ok(api.pending_text(a))
    assert "Lease papers" in r["text"] and "Old one" not in r["text"] and r["late"] == 1 and "private remark" not in r["text"] and r["text"].endswith("Regards,\nRao and Co")
    assert "past their due date" in ok(api.pending_text(a, True))["text"]
    bad(api.pending_text(999))
    b = client(api, "Bare Pvt Ltd", facts={})
    r = ok(api.pending_text(b, days=1))
    assert ("no confirmed due dates" in r["text"]) == (r["asks"] > 0 and not r["soon"])   # "nothing is due" is only said when that is known


def test_forms_named_in_a_title():
    def why(title, type_, **facts):
        row = {"uid": "u", "title": title, "regulator": "MCA", "tags": ["Companies Act / LLP"]}
        c = {"type": type_, "facts": facts}
        return cl._reasons(*cl.flags([row])[0], c, {k for k in cl.FACT_KEYS if cl.fact(c, k) is True})
    t = "Extension of time for filing AOC-4 and MGT-7 without additional fees"
    assert why(t, "private") == ["Files AOC-4 and MGT-7"] and why(t, "opc") == ["Files AOC-4"] and why(t, "llp") == [] and why(t, "partnership") == []
    assert why("Relaxation of fees for Form 11 by LLPs", "llp") == ["LLP"] and why("Extension for AOC-4 XBRL by companies", "private") == ["Private limited company"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
