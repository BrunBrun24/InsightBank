"""Export Trade Republic inventé. Les cours viennent des données fictives : aucun accès à Internet."""

import pytest
from conftest import excel, files

from accounts.stock import prices
from errors import UserError

HEAD = "datetime,date,account_type,category,type,asset_class,name,symbol,shares,price,amount,fee,tax,currency,transaction_id\n"
LINES = """
2026-11-02T08,2026-11-02,DEFAULT,CASH,CUSTOMER_INPAYMENT,,,,,,1000,,,EUR,t1
2026-11-03T08,2026-11-03,DEFAULT,TRADING,BUY,,ETF Monde,MONDE.PA,1.5,100,-150,-1,,EUR,t2
2026-11-03T09,2026-11-03,DEFAULT,TRADING,BUY,,ETF Monde,MONDE.PA,0.5,100,-50,,,EUR,t3
2026-11-04T08,2026-11-04,DEFAULT,TRADING,SELL,,ETF Monde,MONDE.PA,-1,110,110,-1,-2,EUR,t4
2026-11-05T08,2026-11-05,DEFAULT,CASH,CUSTOMER_OUTPAYMENT,,,,,,-300,,,EUR,t5
2026-11-06T08,2026-11-06,DEFAULT,CASH,GIFT,,,,,,20,,,EUR,t6
2026-11-07T08,2026-11-07,DEFAULT,CASH,INCONNU,,,,,,5,,,EUR,t7
2026-11-08T08,2026-11-08,DEFAULT,DELIVERY,MIGRATION,,ETF Monde,MONDE.PA,-1,100,,,,EUR,t8
2026-11-09T08,2026-11-09,DEFAULT,CASH,DIVIDEND,,ETF Monde,MONDE.PA,1,,-0.06,,,EUR,t9
2026-11-10T08,2026-11-10,DEFAULT,CORPORATE_ACTION,SPIN_OFF_CANCELLED,,Fille,EUROPE.PA,-0.5,,,,,,t10
2026-11-11T08,2026-11-11,DEFAULT,CORPORATE_ACTION,SPIN_OFF,,Fille,EUROPE.PA,0.5,,,,,,t11
2026-11-12T08,2026-11-12,DEFAULT,CORPORATE_ACTION,SPIN_OFF,,Fille,EUROPE.PA,0.5,,,,,,t12
2026-11-13T08,2026-11-13,DEFAULT,TRADING,SELL,,Santé,SANTE.PA,-3,50,150,,,EUR,t13
2026-11-14T08,2026-11-14,PEA,CASH,CUSTOMER_INPAYMENT,,,,,,500,,,EUR,p1
2026-11-15T08,2026-11-15,PEA,CASH,PEA_MARKETING,,,,,,10,,,EUR,p2
"""
EXPORT = (HEAD + LINES.strip()).encode()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def nothing(*_):
        raise UserError(prices.OFFLINE)

    monkeypatch.setattr(prices, "search", nothing)


def read(app, **contents):
    return app("import_read", "stock", files(**contents))


def section(app, data, target, account="DEFAULT"):
    result = read(app, export_csv=data)
    return result["token"], app("import_target", result["token"], f"trade_republic:{account}", target)


def everything(s):
    return {s["key"]: {"rows": [r["index"] for r in s["rows"] if r["status"] == "new"], "name": s["suggested_name"]}}


def test_two_accounts_are_found_and_the_user_chooses(demo):
    result = read(demo, export_csv=EXPORT)
    assert [(s["label"], s["count"]) for s in result["sections"]] == [("Compte-titres", 10), ("PEA", 2)]
    assert "où ranger" in demo.error("import_apply", result["token"], {"trade_republic:PEA": {"rows": [0]}})
    token = result["token"]
    choices = {}
    for key in ("trade_republic:DEFAULT", "trade_republic:PEA"):
        choices |= everything(demo("import_target", token, key, "new"))
    demo("import_apply", token, choices)
    assert {"Compte-titres", "PEA"} <= {p["name"] for p in demo("state")["portfolios"]}

    again = read(demo, export_csv=EXPORT)  # reconnus la fois suivante, et rien de nouveau
    assert all(isinstance(s["target"], int) for s in again["sections"])
    assert {r["status"] for s in again["sections"] for r in s["rows"]} == {"known", "error"}

    demo("undo")
    assert not {"Compte-titres", "PEA"} & {p["name"] for p in demo("state")["portfolios"]}


def test_lines_become_the_right_movements(demo):
    token, s = section(demo, EXPORT, "new")
    assert s["ignored"] == {"Opérations annulées": 2, "Transferts internes de Trade Republic": 1}
    by_type = {}
    for row in s["rows"]:
        by_type.setdefault((row["type"], row["ticker"]), []).append(row)
    (bought,) = by_type["buy", "MONDE.PA"]
    assert (bought["amount"], bought["fee"], bought["comment"]) == (200, 1, "2 ordres regroupés")
    assert by_type["sell", "SANTE.PA"][0]["status"] == "error"
    assert {r["comment"] for r in by_type["withdrawal", None]} == {"", "Correction de dividende ETF Monde"}
    received = by_type["buy", "EUROPE.PA"][0]
    assert received["amount"] / received["price"] == pytest.approx(0.5)

    demo("import_apply", token, everything(s))
    portfolio = next(p["id"] for p in demo("state")["portfolios"] if p["name"] == "Compte-titres")
    cash = demo("stock_chart", portfolio)["summary"]["cash"]
    # Les titres reçus ne changent pas l'argent disponible
    assert cash == pytest.approx(1000 - 201 + 110 - 3 - 300 + 20 + 5 - 0.06, abs=0.01)


def test_known_split_is_not_counted_twice(demo):
    demo.api._stock.save_history("MONDE.PA", [], [("2026-11-20", 4.0)])
    lines = [
        "2026-11-03T08,2026-11-03,DEFAULT,TRADING,BUY,,ETF Monde,MONDE.PA,2,100,-200,,,EUR,a",
        "2026-11-19T08,2026-11-19,DEFAULT,CORPORATE_ACTION,SPLIT,,ETF Monde,MONDE.PA,6,,,,,,b",
        "2026-11-25T08,2026-11-25,DEFAULT,TRADING,SELL,,ETF Monde,MONDE.PA,-8,30,240,,,EUR,c",
    ]
    _, s = section(demo, (HEAD + "\n".join(lines)).encode(), "new")
    assert [(r["type"], r["status"], r["warning"]) for r in s["rows"]] == [("sell", "new", ""), ("buy", "new", "")]
    assert "comprises dans les cours" in next(iter(s["ignored"]))


def test_new_isin_replaces_the_old_one(demo):
    lines = [
        "2026-11-03T08,2026-11-03,DEFAULT,TRADING,BUY,,Monde,OLD,2,100,-200,,,EUR,a",
        "2026-11-10T08,2026-11-10,DEFAULT,CORPORATE_ACTION,MERGER,,Monde,OLD,-2,,,,,,b",
        "2026-11-10T08,2026-11-10,DEFAULT,CORPORATE_ACTION,MERGER,,Monde,MONDE.PA,2,,,,,,c",
    ]
    _, s = section(demo, (HEAD + "\n".join(lines)).encode(), "new")
    assert [r["ticker"] for r in s["rows"]] == ["MONDE.PA"]


def test_transactions_saved_without_identifier_are_recognised(demo):
    portfolio = demo("account_create", "stock", "Ancien", "EUR", 0)
    row = {"portfolio_id": portfolio, "date": "2026-11-02", "type": "deposit", "amount": 1000, "fee": 0, "comment": ""}
    demo("transaction_save", None, {**row, "ticker": None, "price": None})
    _, s = section(demo, EXPORT, portfolio)
    assert next(r for r in s["rows"] if r["type"] == "deposit" and r["amount"] == 1000)["status"] == "known"


def test_stock_is_found_by_isin_name_or_created_without_price(demo, monkeypatch):
    added = []
    results = {
        "US0000000001": [{"ticker": "X.MX"}, {"ticker": "XCO"}],
        "US0000000002": [{"ticker": "Y.F"}],
        "Yankee": [{"ticker": "YNK"}],
    }
    monkeypatch.setattr(prices, "search", lambda text: results.get(text, []))
    monkeypatch.setattr(prices, "add_stock", lambda db, ticker, isin=None: added.append((ticker, isin)))
    db = demo.api._stock
    assert prices.find_stock(db, "US0000000001", "Xavier Co") == ("XCO", "")
    ticker, warning = prices.find_stock(db, "US0000000002", "Yankee (Acc)")
    assert ticker == "YNK" and "par son nom" in warning
    ticker, warning = prices.find_stock(db, "FR0000000009", "Disparue")
    assert ticker == "FR0000000009" and "Aucun cours" in warning
    assert added == [("XCO", "US0000000001"), ("YNK", "US0000000002")]


def test_ofx_broker(demo):
    data = b"""<OFX><INVSTMTRS><CURDEF>EUR<INVACCTFROM><BROKERID>courtier.fr<ACCTID>777</INVACCTFROM>
    <BUYSTOCK><INVBUY><INVTRAN><FITID>1<DTTRADE>20261103</INVTRAN><SECID><UNIQUEID>111<UNIQUEIDTYPE>CUSIP</SECID>
    <UNITS>2<UNITPRICE>100<COMMISSION>1.5<TOTAL>-201.5</INVBUY></BUYSTOCK>
    <INCOME><INVTRAN><FITID>2<DTTRADE>20261105</INVTRAN><SECID><UNIQUEID>111</SECID><INCOMETYPE>DIV<TOTAL>3</INCOME>
    <INVBANKTRAN><STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261101<TRNAMT>300<FITID>3</STMTTRN></INVBANKTRAN></INVSTMTRS>
    <SECLIST><SECINFO><SECID><UNIQUEID>111<UNIQUEIDTYPE>CUSIP</SECID><SECNAME>ETF Monde<TICKER>MONDE.PA</SECINFO></SECLIST></OFX>"""
    (s,) = read(demo, releve_ofx=data)["sections"]
    s = demo("import_target", read(demo, releve_ofx=data)["token"], s["key"], "new")
    assert [(r["type"], r["ticker"], r["amount"], r["fee"]) for r in s["rows"]] == [
        ("dividend", "MONDE.PA", 3, 0), ("buy", "MONDE.PA", 200, 1.5), ("deposit", None, 300, 0),
    ]  # fmt: skip


def test_excel_and_unknown_files(demo, home, monkeypatch):
    monkeypatch.setattr(prices, "search", lambda text: [])
    name = demo("import_template", "stock")
    result = read(demo, modele_xlsx=(home / "exports" / name).read_bytes())
    assert result["sections"][0]["count"] == 3
    assert "modèle Excel" in demo.error("import_read", "stock", files(a_csv=b"a,b\n1,2\n"))
    assert "colonnes" in demo.error("import_read", "stock", files(a_xlsx=excel([[1]], ["x"])))


def test_orders_summed_by_an_old_version_are_recognised(demo):
    portfolio = demo("account_create", "stock", "Ancien", "EUR", 0)
    old = {"portfolio_id": portfolio, "date": "2026-11-03", "type": "buy", "ticker": "MONDE.PA", "comment": ""}
    demo("transaction_save", None, {**old, "amount": 200, "price": 100, "fee": 1})
    _, s = section(demo, EXPORT, portfolio)
    assert [r["status"] for r in s["rows"] if r["type"] == "buy" and r["ticker"] == "MONDE.PA"] == ["known"] * 2
