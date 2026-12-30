"""Relevés inventés, écrits comme ceux de BNP Paribas."""

import pytest
from conftest import excel, files

from accounts.bank.labels import clean

HEADER = ["Date operation", "Libelle operation", "Montant operation en euro"]
CODE = "3C03A09D05DE403A88D875C2E9D79E84"
CSV = f""""Compte";"Compte";****1234;11/12/2026;;417,91
21/11/2026;VIREMENT INSTANTANE EMIS;VIR SEPA INST EMIS;VIR SEPA INST EMIS /MOTIF WERO {CODE} RGLAGE DE LA MONTRE /BEN CAMILLE D /REFDO {CODE} /REFBEN 7E6B;-80,00
16/11/2026;VIREMENT;VIR CPTE A CPTE RECU;VIR CPTE A CPTE RECU /DE MR LOUIS MARTIN /MOTIF ACHAT CHAUSSURES /REF;1 100,00
28/11/2026;PAIEMENT CB;FACTURE CARTE;FACTURE CARTE DU 141126 UEP*DAC SUPER U SAINT GEORGES   CARTE   4974XXXXXXXX1111;-73,80
30/11/2026;PAIEMENT CB;FACTURE CARTE;FACTURE CARTE DU 201126 BAR DU COIN     CARTE   4974XXXXXXXX1111                FRA     2,50EUR;-2,50
30/11/2026;PAIEMENT CB;FACTURE CARTE;FACTURE CARTE DU 201126 BAR DU COIN     CARTE   4974XXXXXXXX1111                FRA     2,50EUR;-2,50
31/11/2026;PAIEMENT CB;FACTURE CARTE;VIR SEPA RECU /DE X;-1,00
02/12/2026;COMMISSIONS;COMMISSIONS;COMMISSIONS COTISATION OFFRE GROUPEE;-6,15
""".encode()


def ofx(*operations, number="00000001234", bank="30004") -> bytes:
    lines = "".join(
        f"<STMTTRN><TRNTYPE>X</TRNTYPE><DTPOSTED>{day}010000.000</DTPOSTED><TRNAMT>{amount}</TRNAMT><FITID>{i}</FITID>"
        f"<NAME>{name}</NAME><MEMO>{memo[:69]}</MEMO></STMTTRN>"
        for i, (day, amount, name, memo) in enumerate(operations)
    )
    return (
        f"<?xml version='1.0'?><OFX><STMTRS><CURDEF>EUR</CURDEF><BANKACCTFROM><BANKID>{bank}</BANKID>"
        f"<ACCTID>{number}</ACCTID></BANKACCTFROM><BANKTRANLIST>{lines}</BANKTRANLIST></STMTRS></OFX>"
    ).encode()


SAME_IN_OFX = ofx(
    ("20261121", "-80.00", "VIR SEPA INST EMIS", f"/MOTIF WERO {CODE} RGLAGE DE LA MONTRE /BEN CAMILLE D"),
    ("20261128", "1100.00", "VIR CPTE A CPTE RECU", "/DE MR LOUIS MARTIN /MOTIF ACHAT CHAUSSURES /REF"),
    ("20261128", "-73.80", "FACTURE CARTE", "DU 141126 UEP*DAC SUPER U SAINT GEORGES   CARTE   4974XXXXXXXX1111"),
    ("20261130", "-2.50", "FACTURE CARTE", "DU 201126 BAR DU COIN     CARTE   4974XXXXXXXX1111                FRA "),
    ("20261130", "-2.50", "FACTURE CARTE", "DU 201126 BAR DU COIN     CARTE   4974XXXXXXXX1111                FRA "),
    ("20261130", "-6.15", "COMMISSIONS", "COTISATION OFFRE GROUPEE"),
)


def load(app, name=None, **contents):
    """Lit des fichiers et enregistre tout ce qui est nouveau."""
    read = app("import_read", "bank", files(**contents))
    choices = {
        s["key"]: {"rows": [r["index"] for r in s["rows"] if r["status"] == "new"], "name": name or s["suggested_name"]}
        for s in read["sections"]
    }
    return read, lambda: app("import_apply", read["token"], choices)


def statuses(read):
    return [row["status"] for row in read["sections"][0]["rows"]]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (f"VIR SEPA INST EMIS /MOTIF WERO {CODE} ABONNEMENT TRAIN /BEN CAMILLE D", (None, "ABONNEMENT TRAIN", "À CAMILLE D")),
        (f"VIR SEPA INST RECU /DE MME CAMILLE D /REF {CODE} /MOTIF", (None, "CAMILLE D", "")),
        ("VIR SEPA RECU /DE MUTUELLE /MOTIF PM26/11   BBGDFJPHAIKGK /REF X", (None, "MUTUELLE", "Motif : PM26/11 BBGDFJPHAIKGK")),
        ("VIR CPTE A CPTE EMIS/ MOTIF ACHAT PC/ BEN MARTIN LOUIS /REFDO", (None, "ACHAT PC", "À MARTIN LOUIS")),
        ("VIREMENT FAVEUR TIERS VR.PERMANENT ABONNEMENT TRAIN", (None, "ABONNEMENT TRAIN", "")),
        (" REMBOURST CB DU 020226 BOUTIQUE        CLICHY          CARTE   4974XXXXXXXX1111", ("2026-02-02", "REMBOURSEMENT BOUTIQUE", "")),
        ("RETRAIT DAB 21/02/25 18H05 39414A11 CAISSE DU BOURG", ("2025-02-21", "RETRAIT DAB", "CAISSE DU BOURG")),
        ("REMISE CHEQUES BORDEREAU 03098329   /NOPT", (None, "REMISE CHEQUES", "Bordereau 03098329")),
        ("PRLV SEPA OPERATEUR MOBILE ECH/071226 ID EMETTEUR/FR65", (None, "OPERATEUR MOBILE", "")),
        ("Courses du samedi", (None, "Courses du samedi", "")),
    ],
)  # fmt: skip
def test_useful_words_are_found(raw, expected):
    assert clean(raw) == expected


def test_bank_is_recognised_and_account_created(app):
    read, apply = load(app, releve_csv=CSV)
    (section,) = read["sections"]
    assert (section["format"], section["label"], section["target"]) == (
        "BNP Paribas",
        "Compte se terminant par 1234",
        "new",
    )
    assert [r["label"] for r in section["rows"]][-1] == "DAC SUPER U"
    assert section["rejected"][0]["line"] == 7 and "date illisible" in section["rejected"][0]["reason"]
    assert apply()["added"] == 6
    assert [a["name"] for a in app("state")["accounts"]] == ["Compte"]
    montre = next(r for r in app("operations") if r["amount"] == -80)
    assert (montre["label"], montre["comment"]) == ("REGLAGE DE LA MONTRE", "À CAMILLE D") and CODE in montre[
        "raw_label"
    ]

    app("undo")
    assert app("operations") == [] and app("state")["accounts"] == []


def test_csv_and_ofx_of_the_same_account_do_not_double(app):
    load(app, releve_csv=CSV)[1]()
    read, _ = load(app, releve_ofx=SAME_IN_OFX)
    assert read["sections"][0]["target"] == app("state")["accounts"][0]["id"]
    assert statuses(read) == ["known"] * 6
    # Les deux fichiers déposés ensemble, dans une base vide
    app("undo")
    both, _ = load(app, a_csv=CSV, b_ofx=SAME_IN_OFX)
    assert statuses(both).count("new") == 6


def test_same_purchase_later_is_not_a_duplicate(app):
    load(app, a_ofx=ofx(("20261102", "-10", "VIR SEPA INST EMIS", "/MOTIF CADEAU /BEN CAMILLE D")))[1]()
    read, _ = load(app, b_ofx=ofx(("20261110", "-10", "VIR SEPA INST EMIS", "/MOTIF CADEAU /BEN CAMILLE D")))
    assert statuses(read) == ["new"]


def test_deleted_operation_does_not_come_back(app):
    load(app, releve_csv=CSV)[1]()
    app("operations_delete", [app("operations")[0]["id"]])
    assert statuses(load(app, releve_csv=CSV)[0]).count("deleted") == 1
    app("undo")
    assert statuses(load(app, releve_csv=CSV)[0]).count("deleted") == 0


def test_two_accounts_in_one_import(app):
    line = ("20261121", "-5.00", "FACTURE CARTE", "DU 201126 KIOSQUE")
    read, apply = load(app, a_ofx=ofx(line), b_ofx=ofx(line, number="99998888"))
    assert [s["key"] for s in read["sections"]] == ["bnp:1234", "bnp:8888"]
    assert "nom différent" in app.error(
        "import_apply", read["token"], {s["key"]: {"rows": [0], "name": "A"} for s in read["sections"]}
    )
    app("import_target", read["token"], "bnp:8888", "skip")
    assert apply()["added"] == 1


def test_classified_by_history_rule_then_merchant(app):
    def child(category, name):
        rows = next(c["children"] for c in app("state")["categories"] if c["name"] == category)
        return next(s["id"] for s in rows if s["name"] == name)

    fuel = child("Transport", "Carburant & Péage")
    gift = child("Vie Quotidienne", "Cadeaux & Dons")
    food = child("Alimentation", "Restaurants & Fast-food")
    app(
        "rule_save",
        None,
        [{"field": "Libellé", "operator": "commence par", "values": ["VIR SEPA INST EMIS /MOTIF WERO"]}],
        gift,
    )
    read, _ = load(app, releve_csv=CSV, b_ofx=ofx(("20261121", "-9", "FACTURE CARTE", "DU 201126 KFC")))
    found = {r["label"]: (r["sub_category_id"], r["found_by"]) for r in read["sections"][0]["rows"]}
    assert found["DAC SUPER U"] == (fuel, "guess")
    assert found["KFC"] == (food, "guess")
    assert found["REGLAGE DE LA MONTRE"] == (gift, "rule")
    choice = {"rows": [r["index"] for r in read["sections"][0]["rows"]], "name": "Courant"}
    kfc = next(r["index"] for r in read["sections"][0]["rows"] if r["label"] == "KFC")
    app("import_apply", read["token"], {"bnp:1234": {**choice, "categories": {kfc: gift}}})
    later, _ = load(app, c_ofx=ofx(("20261221", "-7", "FACTURE CARTE", "DU 201226 KFC")))
    assert (later["sections"][0]["rows"][0]["sub_category_id"], later["sections"][0]["rows"][0]["found_by"]) == (
        gift,
        "history",
    )


def test_excel_for_an_unknown_bank_keeps_real_twins(app):
    rows = [["05/12/2026", "Café", -2.5], ["05/12/2026", "Café", -2.5], ["2026-12-06", "Salaire", 2000]]
    data = excel(rows, HEADER)
    assert load(app, "Autre", releve_xlsx=data)[1]()["added"] == 3
    again, _ = load(app, releve_xlsx=data)
    assert statuses(again) == ["known"] * 3 and again["sections"][0]["label"] == ""


def test_other_bank_in_old_ofx_format(app):
    data = (
        b"OFXHEADER:100\nDATA:OFXSGML\n\n<OFX>\n<STMTRS>\n<CURDEF>EUR\n<BANKID>99999\n<ACCTID>5555\n<BANKTRANLIST>\n"
        b"<STMTTRN>\n<DTPOSTED>20261203\n<TRNAMT>-12,40\n<FITID>1\n<NAME>LIBRAIRIE &amp; CIE\n</STMTTRN>\n</BANKTRANLIST>"
    )
    row = load(app, releve_ofx=data)[0]["sections"][0]["rows"][0]
    assert (row["date"], row["amount"], row["label"]) == ("2026-12-03", -12.4, "LIBRAIRIE & CIE")


def test_messages_are_clear(app):
    def message(**contents):
        return app.error("import_read", "bank", files(**contents))

    assert "colonnes" in message(a_xlsx=excel([[1]], ["x"]))
    assert "date illisible" in message(a_xlsx=excel([["hier", "x", 1]], HEADER))
    assert "Excel lisible" in message(a_xlsx=b"nimporte quoi")
    assert "modèle Excel" in message(a_csv=b"date,libelle,montant\n2026-01-01,x,3\n")
    assert "n'est pas un fichier CSV, OFX ou Excel" in message(a_pdf=b"%PDF")
    assert "expiré" in app.error("import_apply", "inconnu", {})


def test_template_can_be_imported(app, home):
    name = app("import_template", "bank")
    read, _ = load(app, modele_xlsx=(home / "exports" / name).read_bytes())
    assert len(read["sections"][0]["rows"]) == 2


def test_old_labels_are_shortened_once(home, app):
    from conftest import Client

    account = app("account_create", "bank", "Courant", "EUR", 0)
    raw = f"VIR SEPA INST EMIS /MOTIF WERO {CODE} CADEAU /BEN CAMILLE D /REFDO {CODE}"
    app(
        "operation_save",
        None,
        {
            "account_id": account,
            "date": "2026-11-01",
            "label": raw,
            "amount": -5,
            "comment": "",
            "sub_category_id": None,
        },
    )
    row = Client()("operations")[0]
    assert (row["label"], row["comment"], row["raw_label"]) == ("CADEAU", "À CAMILLE D", raw)


def test_unknown_account_is_never_put_in_the_wrong_place(app):
    load(app, releve_csv=CSV)[1]()
    savings = ofx(("20261121", "3.00", "VIR CPTE A CPTE RECU", "/DE MARTIN /MOTIF EPARGNE"), number="8012")
    read, _ = load(app, livret_ofx=savings)
    assert read["sections"][0]["target"] is None and read["sections"][0]["rows"] == []
    assert "où ranger" in app.error("import_apply", read["token"], {"bnp:8012": {"rows": [0], "name": "x"}})


def test_statement_without_number_joins_the_only_account(app):
    columns = ["Date operation", "Libelle court", "Type operation", "Libelle operation", "Montant operation en euro"]
    old = excel([["05/01/2025", "PAIEMENT CB", "FACTURE CARTE", "DU 040125 KIOSQUE", -3]], columns)
    read, _ = load(app, ancien_xlsx=old, recent_csv=CSV)
    assert [(s["key"], s["count"]) for s in read["sections"]] == [("bnp:1234", 7)]
