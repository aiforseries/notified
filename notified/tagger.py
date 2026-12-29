"""Keyword-based topic tagging (offline, free). Rules come from tag_rules.json; users can edit a copy."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

from .models import Item
from .paths import resource

# Regulator -> home topic, so every item gets at least one meaningful topic.
REGULATOR_DEFAULT = {
    "ICAI": "Audit & Assurance", "NFRA": "Audit & Assurance", "MCA": "Companies Act / LLP",
    "ICSI": "Companies Act / LLP", "CBDT": "Income Tax / TDS", "CBIC": "GST", "GSTN": "GST",
    "DGFT": "Customs & Foreign Trade", "SEBI": "SEBI / Listing", "RBI": "Banking / NBFC / FEMA",
    "MoLE": "Labour & Payroll", "EPFO": "Labour & Payroll", "ESIC": "Labour & Payroll",
    "MeitY": "Data Protection / IT", "CERT-In": "Data Protection / IT", "IBBI": "Insolvency & Valuation",
    "IFSCA": "IFSC / GIFT City", "IRDAI": "Insurance & Pension", "PFRDA": "Insurance & Pension",
    "CCI": "Competition Law",
}
# Tags that mean "not a professional update": they replace every other topic on the item.
NOISE_TAGS = ("Internal / Admin", "Enforcement news", "Students / Exams", "Events & CPE")
FLAG_TAGS = ("Deadline / Extension", "Posted late", "Key change")
# Regulators whose posts span many subjects: their home topic applies only when nothing more specific matches.
WEAK_DEFAULT = {"ICAI", "ICSI"}
# A noise tag hides the entry, so it must never rest on one stray word in a formal document ("Competition Commission
# ... Regulations", "Export Promotion Mission", "TDS on procurement"). This is code rather than tag_rules.json so that
# it also holds for users who have edited their copy of the rules.
FORMAL_TYPES = {"Regulation", "Gazette Notification", "Notification", "Circular", "General Circular", "Master Circular",
                "Master Direction", "Directions", "FEMA Notification", "Instruction", "Public Notice", "Trade Notice",
                "Guideline", "Guidelines", "Guidance Note", "Order", "Discussion Paper", "Consultation Paper",
                "Exposure Draft", "Advisory", "FAQ", "Inspection Report", "AQR Report", "FRQR Report"}
# These bodies also publish their exams, courses and staff matters as notifications and circulars.
_LABOUR = {"MoLE", "EPFO", "ESIC"}
_HOUSEKEEPING = {"ICAI", "ICSI"} | _LABOUR
# What does make a formal document a staff matter.
_STAFF_RX = re.compile(
    r"seniority list|departmental promotion committee|on deputation basis|recruitment (?:rules|regulations|to|for|of)\b"
    r"|transfers? (?:and|&) postings?|filling[- ]up of (?:(?:the|an?|one|various|vacant|\d+) )*(?:vacanc|posts?\b)(?!.*\b(?:independent|auditor))"
    r"|expression of interest for (?:the )?(?:empanel|engag|hiring|appoint|select|conduct|provid)", re.I)
# What makes a labour body's document a professional matter although it also names a staff word.
_LABOUR_LAW_RX = re.compile(
    r"minimum wages?|variable dearness allowance|\bcode on\b|labour codes?|wage ceiling|contribution|\bgratuity\b"
    r"|(?:rules|regulations|scheme|act|code),? (?:19|20)\d\d", re.I)
# Written for the pages of the housekeeping bodies; elsewhere they are ordinary words ("User manual for Form 10B").
_COMMITTEE_PAGE_RX = re.compile(r"\b(?:user manuals?|register on|archives|newsletters?)\b|https?://\S+", re.I)
_DEVANAGARI = re.compile(r"[\u0900-\u097F]+")
_RAJBHASHA = "राजभाषा"             # Rajbhasha: official-language notices, housekeeping from anyone
_HINDI_NOTICES = {"ESIC", "EPFO"}  # whose Hindi-only posts are mostly that; elsewhere Hindi may be the only version
_LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
RULES_FILE = "tag_rules.json"
_SHIPPED_NOTE = ".tag_rules.shipped"  # hash of the rules version we last copied in


class Tagger:
    def __init__(self, rules_file: Path | None = None):
        path = rules_file if rules_file and rules_file.exists() else resource(RULES_FILE)
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        self.rules: list[tuple[str, re.Pattern]] = []
        for tag, words in raw.items():
            if tag.startswith("_") or not words:
                continue
            alt = "|".join(f"(?:{w})" for w in words)
            try:
                self.rules.append((tag, re.compile(rf"(?<![A-Za-z0-9])(?:{alt})(?![a-z])", re.I)))
            except re.error:  # a typo in a user's edited rule shouldn't stop tagging
                continue

    def tags_for(self, title: str, ref_no: str, doc_type: str, regulator: str) -> list[str]:
        if len(_LATIN_WORD.findall(title)) >= 3 or regulator not in _HINDI_NOTICES:
            # bilingual titles are judged by their English; a Hindi title alone is no reason to hide a document
            title = _DEVANAGARI.sub(lambda m: m.group(0) if m.group(0) == _RAJBHASHA else " ", title)
        text = f"{title} {_DEVANAGARI.sub(' ', ref_no)} {doc_type}"
        admin = text if regulator in _HOUSEKEEPING else _COMMITTEE_PAGE_RX.sub(" ", text)
        tags = [t for t, rx in self.rules if rx.search(admin if t == "Internal / Admin" else text)
                and not self._shielded(t, title, doc_type, regulator)]
        if "Customs & Foreign Trade" in tags and regulator in ("CBDT", "GSTN"):
            tags.remove("Customs & Foreign Trade")
        d = REGULATOR_DEFAULT.get(regulator)
        if d and d in tags and regulator not in WEAK_DEFAULT:
            tags.remove(d)
            tags.insert(0, d)  # the regulator's home topic leads (e.g. RBI -> Banking, then Risk)
        elif d and d not in tags:
            professional = [t for t in tags if t not in FLAG_TAGS and t not in NOISE_TAGS]
            if regulator in WEAK_DEFAULT and professional:
                pass  # e.g. an ICAI Direct Taxes Committee post belongs under Income Tax, not Audit
            else:
                tags.insert(0, d)
        for noise in NOISE_TAGS:  # housekeeping / enforcement news / student notices: not professional topics
            if noise in tags:
                return [noise] + (["Deadline / Extension"] if noise == "Students / Exams" and
                                  "Deadline / Extension" in tags else [])
        return tags

    @staticmethod
    def _shielded(tag: str, title: str, doc_type: str, regulator: str) -> bool:
        """True if this noise tag must not apply to this document, whatever stray word in the title matched."""
        if tag not in NOISE_TAGS:
            return False
        if regulator in _HOUSEKEEPING:
            return (tag == "Internal / Admin" and regulator in _LABOUR and doc_type in FORMAL_TYPES | {"What's New"}
                    and bool(_LABOUR_LAW_RX.search(title)) and not _STAFF_RX.search(title))
        if tag == "Internal / Admin":  # CCI releases name hospitals, sports teams and rigged tenders as parties
            return (doc_type in FORMAL_TYPES or (regulator == "CCI" and doc_type == "Press Release")
                    ) and not _STAFF_RX.search(title)
        return doc_type in FORMAL_TYPES

    def tag(self, item: Item) -> list[str]:
        return self.tags_for(item.title, item.ref_no, item.doc_type, item.regulator)

    def retag(self, rows: list[dict]) -> list[dict]:
        """Apply the current rules to stored rows (so improved rules also fix items fetched earlier)."""
        for r in rows:
            keep = [t for t in r.get("tags") or [] if t == "Posted late"]
            r["tags"] = self.tags_for(r.get("title", ""), r.get("ref_no", ""), r.get("doc_type", ""),
                                      r.get("regulator", "")) + keep
        return rows


def _digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest()  # ignore CRLF/LF


def ensure_rules(output_dir: Path) -> Path:
    """The user's editable copy of the rules lives in the output folder. Copy it in on first use, and
    refresh it with improved shipped rules only if the user hasn't edited it since we last copied it."""
    output_dir.mkdir(parents=True, exist_ok=True)
    user, shipped, note = output_dir / RULES_FILE, resource(RULES_FILE), output_dir / _SHIPPED_NOTE
    if not user.exists():
        shutil.copy(shipped, user)
        note.write_text(_digest(user))
        return user
    if _digest(user) == _digest(shipped):
        note.write_text(_digest(user))
        return user
    last = note.read_text().strip() if note.exists() else ""
    if last and last == _digest(user):  # untouched since our last copy -> safe to update
        shutil.copy(shipped, user)
        note.write_text(_digest(user))
    elif not last and _is_older_shipped(user):  # pre-0.4 copy made before we kept a note
        shutil.copy(shipped, user)
        note.write_text(_digest(user))
    return user


# Hashes of shipped rules files, so that untouched copies without the note can be upgraded too.
_OLD_SHIPPED = {
    "40c54fb324114672080822cb41c2e3c4d9cc127af755b660ed97775180d85b4d",
    "538d1202d1b9ed1717ee6bd52a38265830a190ceef688850bb6b112b8213dd4a",
    "88ad1cd33fd863d029407710c5facea3f473f5e0cf63dba31d3740df2b914729",  # v0.5.2
}


def _is_older_shipped(p: Path) -> bool:
    return _digest(p) in _OLD_SHIPPED
