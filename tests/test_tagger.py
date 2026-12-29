"""Tests for notified.tagger with the shipped rules. Titles are real ones. Run: python tests/test_tagger.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notified.tagger import NOISE_TAGS, Tagger  # noqa: E402

TAGGER = Tagger()


def tags(regulator, title, doc_type="", ref=""):
    return TAGGER.tags_for(title, ref, doc_type, regulator)


def hidden(*a, **k) -> bool:
    return bool(set(tags(*a, **k)) & set(NOISE_TAGS))


def test_regulatory_documents_are_never_hidden():
    for a in (
        ("CCI", "The Competition Commission of India (Commitment) Amendment Regulations, 2026", "Regulation"),
        ("CCI", "Consultation on \"Draft Amendments to Competition Commission of India (Commitment) Regulations, 2024\"", "Notice"),
        ("CCI", "Commission approves acquisition of certain shareholding of Yatharth Hospital & Trauma Care Services", "Press Release"),
        ("DGFT", "Guidelines for Market Access Support under Export Promotion Mission (EPM) - Niryat Disha", "Trade Notice"),
        ("SEBI", "Gazette notification for renewal of recognition to AMC Repo Clearing limited.", "Notification"),
        ("PFRDA", "Clarification on engagement of Pension Agents under the PFRDA (Point of Presence) Regulations 2018", "Circular"),
        ("IRDAI", "IRDAI (Actuarial, Finance and Investment Functions of Insurers), (Amendment) Regulations, 2026", "Regulation",
         "भारतीय बीमा विनियामक और विकास प्राधिकरण (संशोधन) विनियम"),
        ("MCA", "Clarification on holding of Annual General Meeting through Video Conference (VC)", "Press Release"),
        ("CBDT", "Convention between India and Brazil for the avoidance of double taxation", "Notification"),
        ("CBIC", "Guidelines on arrest and bail under the CGST Act", "Instruction"),
        ("CBIC", "Exemption from customs duty on specified drugs and medicines", "Notification"),
        ("SEBI", "Tender offer route for buy-back of securities", "Circular"),
        ("MCA", "Appointment of auditor in casual vacancy: relaxation of time", "General Circular"),
    ):
        assert not hidden(*a), (a, tags(*a))


def test_formal_documents_survive_a_stray_staff_word():
    for a in (   # all but the last block are real documents that the default view was missing
        ("IRDAI", "Guidelines on providing AYUSH coverage in Health Insurance policies", "Circular"),
        ("IRDAI", "Standards and Benchmarks for the Hospitals in the Provider Network", "Circular"),
        ("PFRDA", "Central Government employees on Deputation / Foreign service to submit Physical Form A2 to opt for UPS", "Circular"),
        ("PFRDA", "Broad Guidelines on Empanelment of Brokers by Pension Funds", "Circular"),
        ("RBI", "Exim Bank's Government of India supported Line of Credit for procurement of defence equipment", "Notification"),
        ("DGFT", "प्रक्रिया पुस्तिक के पैरा 2.08 में संशोधन के संबंध में।", "Public Notice"),

        ("CBDT", "TDS on procurement of goods under section 194Q", "Circular"),
        ("CBDT", "Clarification regarding valuation of LTC perquisite", "Circular"),
        ("PFRDA", "NPS exit at superannuation", "Circular"),
        ("MCA", "Manner of filling of vacancies of independent directors", "Gazette Notification"),
        ("CBIC", "GST on supply of drugs and consumables by hospitals to in-patients", "Circular"),
        ("MoLE", "Variable Dearness Allowance: revised minimum wages", "Order"),
        ("CERT-In", "Vulnerability in Zoom conference client", "Advisory"),
        ("GSTN", "User Manual on Invoice Management System", "Advisory"),
        ("GSTN", "Taxpayers can register on IMS from 1 January", "Advisory"),
    ):
        assert not hidden(*a), (a, tags(*a))


def test_ordinary_words_outside_the_bodies_they_were_written_for():
    for a in (
        ("CBDT", "User manual for Form 10B and 10BB is now available", "Update"),
        ("CCI", "Form I combination of Manipal Hospitals in Karnataka", "Notice"),
        ("CBIC", "GST Council recommendations: exemption for hospitals in rural areas", "Press Release"),
        ("IRDAI", "स्वास्थ्य बीमा पर मास्टर परिपत्र", "Notice"),
        ("ICAI", "Clarification on tenders for statutory audit", "Announcement"),
    ):
        assert not hidden(*a), (a, tags(*a))
    assert hidden("ICAI", "Committee newsletter, December 2026", "Announcement")
    assert hidden("MeitY", "राजभाषा पखवाड़ा का आयोजन", "News")


def test_edited_rules_cannot_hide_formal_documents():
    import json
    import tempfile
    with tempfile.TemporaryDirectory() as d:   # the v0.5.x words a user's edited copy still carries
        f = Path(d) / "rules.json"
        f.write_text(json.dumps({"Internal / Admin": ["promotion", "drug", "tender", "hospitals?"],
                                 "Events & CPE": ["competitions?"]}), encoding="utf-8")
        t = Tagger(f)
        assert t.tags_for("Support under Export Promotion Mission", "", "Trade Notice", "DGFT") == ["Customs & Foreign Trade"]
        assert t.tags_for("Competition Commission (Commitment) Regulations", "", "Regulation", "CCI") == ["Competition Law"]


def test_noise_is_still_hidden():
    for a, want in {
        ("ICAI", "Certificate Course on Forex and Treasury Management", "Announcement"): "Events & CPE",
        ("ICAI", "Two-day National Conference at Jaipur", "Announcement"): "Events & CPE",
        ("ICSI", "Result of Company Secretaries Examinations June 2026 Session", "Press Release"): "Students / Exams",
        ("MoF", "DRI seizes cocaine worth Rs 40 crore at Mumbai airport", "Press Release"): "Enforcement news",
        ("ESIC", "Regular promotion to the grade of Assistant", "Circular"): "Internal / Admin",
        ("ESIC", "Seniority list of UDC", "Circular"): "Internal / Admin",
        ("ESIC", "Purchase of drugs and dressings", "Circular"): "Internal / Admin",
        ("MoLE", "Prime Minister inaugurates 220 bedded ESIC Hospital", "Press Release"): "Internal / Admin",
        ("MoLE", "Engagement of Assessors in CGIT-cum-LCs/NITs on contract basis", "Notification"): "Internal / Admin",
        ("MeitY", "Filling up of vacancy on deputation", "Gazette Notification"): "Internal / Admin",
        ("IRDAI", "Annulment of Expression of interest for Empanelment of Advertising Agencies", "Circular"): "Internal / Admin",
        ("MCA", "Ministry of Corporate Affairs Recruitment Rules, 2026", "Gazette Notification"): "Internal / Admin",
        ("ESIC", "Recruitment Regulations, 2026 for the post of Assistant: seniority list", "Circular"): "Internal / Admin",
        ("ESIC", "राजभाषा नियमों का अनुपालन संबंधी निर्देश", "Circular"): "Internal / Admin",
    }.items():
        assert tags(*a)[0] == want, (a, tags(*a))


def test_topics_and_flags():
    assert tags("CBIC", "Seeks to extend the due date for GSTR-3B", "Notification")[0] == "GST"
    assert "Deadline / Extension" in tags("CBDT", "Extension of due date for filing of ITR", "Circular")
    assert "Key change" in tags("RBI", "Reserve Bank of India (Digital Lending) Directions, 2026", "Directions")
    assert tags("CERT-In", "Multiple Vulnerabilities in Apple Products", "Advisory")[0] == "Data Protection / IT"
    assert tags("ICAI", "Direct Taxes Committee: income-tax return FAQs")[0] == "Income Tax / TDS"   # not Audit by default


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
