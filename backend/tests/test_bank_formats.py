"""Čtení výpisů různých bank. Data jsou smyšlená; hlavičky napodobují různé podoby exportů
(názvy, pořadí i počet sloupců), aby čtení nezáviselo na jedné bance."""
import base64

import pytest

from bank_accounts import find_symbol, symbol_list
from bank_csv import parse_amount, parse_date
from bank_parser import parse_bank_file

OWN = "2000145399/0100"


def one(tx, **expected):
    assert {k: tx[k] for k in expected} == expected


CSV_VARIANTS = {
    # úvodní blok s údaji o účtu, kód banky zvlášť, znaménko u částky
    "objem": (
        '"Výpis č. 3/2026 z účtu ""2000145399/0100"""\n"Počáteční stav účtu";"1000,00"\n\n'
        '"ID pohybu";"Datum";"Objem";"Měna";"Protiúčet";"Název protiúčtu";"Kód banky";"Název banky";"KS";"VS";"SS";'
        '"Uživatelská identifikace";"Zpráva pro příjemce";"Typ";"Provedl";"Upřesnění";"Poznámka";"BIC";"ID pokynu"\n'
        '"1";"15.03.2026";"2500,00";"CZK";"19-2000145399";"Eva Ukázková";"0800";"Banka";"";"0000000012";"7";"";'
        '"Byt 12";"Příjem převodem uvnitř banky";"";"";"";"";"9"\n'
        '"2";"16.03.2026";"-1250,50";"CZK";"35-123456";"Elektrárna Vzor";"0100";"Banka";"";"";"";"";"Záloha";"Platba";"";"";"";"";"8"\n'),
    # vlastní účet v „Číslo účtu“, víc dat i částek, čárka jako oddělovač, datum ISO
    "vlastni_ucet": (
        "Číslo účtu,Datum provedení,Datum zaúčtování,Název účtu,Číslo protiúčtu,Název protiúčtu,Zpráva,VS,SS,"
        "Původní částka a měna,Zaúčtovaná částka,Měna účtu,Poplatek\n"
        '2000145399/0100,2026-03-14,2026-03-15,SVJ Vzor,19-2000145399/0800,Eva Ukázková,Byt 12,12,7,"100,00 EUR","2 500,00",CZK,"0,00"\n'
        '2000145399/0100,2026-03-16,2026-03-16,SVJ Vzor,35-123456/0100,Elektrárna Vzor,Záloha,,,"-1 250,50 CZK","-1 250,50",CZK,"0,00"\n'),
    # směr platby ve vlastním sloupci, částka bez znaménka
    "smer": (
        "Datum provedení;Směr úhrady;Typ úhrady;Částka v měně účtu;Poplatek v měně účtu;Název protistrany;"
        "Číslo účtu protistrany;Variabilní symbol;Specifický symbol;Zpráva pro příjemce\n"
        "15/03/2026;Příchozí;Převod;2500,00;0,00;Eva Ukázková;19-2000145399/0800;12;7;Byt 12\n"
        "16/03/2026;Odchozí;Převod;1250,50;0,00;Elektrárna Vzor;35-123456/0100;;;Záloha\n"),
    # dva sloupce příjem / výdej, tabulátor, hlavička bez diakritiky a s podtržítky
    "dva_sloupce": (
        "DATUM_ZAUCTOVANI\tPRIJEM\tVYDEJ\tPROTIUCET\tKOD_BANKY\tNAZEV_PROTIUCTU\tVARIABILNI_SYMBOL\tSS\tPOZNAMKA\n"
        "15.3.2026\t2 500,00\t\t19-2000145399\t800\tEva Ukázková\t12\t7\tByt 12\n"
        "16.3.2026\t\t1 250,50\t35-123456\t100\tElektrárna Vzor\t\t\tZáloha\n"
        "Celkem\t2 500,00\t1 250,50\t\t\t\t\t\t\n"),
    # anglická hlavička, IBAN, ochrana úvodních nul pro Excel
    "anglicky": (
        "Booking Date;Partner Name;Partner IBAN;Amount;Currency;Variable symbol;Specific symbol;Note\n"
        '2026-03-15;Eva Ukázková;CZ65 0800 0000 1920 0014 5399;+2500.00;CZK;="0012";7;Byt 12\n'
        "2026-03-16;Elektrárna Vzor;35-123456/0100;-1250.50;CZK;;;Záloha\n"),
    # křížky v hlavičce, „Plátce/Příjemce“ je jméno, prázdné řádky a zůstatek
    "krizky": (
        "Klient;SVJ Vzor;;;;;;;;\n\n#Datum uskutečnění transakce;#Datum zaúčtování transakce;#Popis transakce;#Zpráva pro příjemce;"
        "#Plátce/Příjemce;#Číslo účtu plátce/příjemce;#KS;#VS;#SS;#Částka transakce;#Účetní zůstatek po transakci;\n"
        '14-03-2026;2026-03-15;;Byt 12;Eva Ukázková;\'19-2000145399/0800\';;12;7;2 500,00;3 500,00;\n'
        '2026-03-16;2026-03-16;;Záloha;Elektrárna Vzor;35-123456/0100;;;;-1 250,50;2 249,50;\n'),
}


@pytest.mark.parametrize("name", CSV_VARIANTS)
def test_csv_of_various_banks(name):
    txs = parse_bank_file(CSV_VARIANTS[name], "vypis.csv", OWN)
    assert len(txs) == 2
    one(txs[0], date="2026-03-15", amount=2500.0, is_credit=True, variable_symbol="12", specific_symbol="7",
        counter_account="19-2000145399/0800")
    assert "Eva Ukázková" in txs[0]["message"] and "Byt 12" in txs[0]["message"]
    assert "SVJ Vzor" not in txs[0]["message"]
    one(txs[1], date="2026-03-16", amount=1250.5, is_credit=False, variable_symbol="", counter_account="35-123456/0100")


CAMT = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>
<Bal><Amt Ccy="CZK">1000.00</Amt><CdtDbtInd>CRDT</CdtDbtInd></Bal>
<Ntry><Amt Ccy="CZK">2500.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>BOOK</Sts><BookgDt><Dt>2026-03-15</Dt></BookgDt>
 <NtryDtls><TxDtls><Refs><EndToEndId>/VS/0000000012/SS/7/KS/0308</EndToEndId></Refs>
 <RltdPties><Dbtr><Nm>Eva Ukázková</Nm></Dbtr><DbtrAcct><Id><IBAN>CZ6508000000192000145399</IBAN></Id></DbtrAcct></RltdPties>
 <RmtInf><Ustrd>Byt 12</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>
<Ntry><Amt Ccy="CZK">1250.50</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts><BookgDt><DtTm>2026-03-16T10:00:00</DtTm></BookgDt>
 <NtryDtls><TxDtls><RltdPties><Cdtr><Pty><Nm>Elektrárna Vzor</Nm></Pty></Cdtr><CdtrAcct><Id><Othr><Id>35-123456</Id></Othr></Id></CdtrAcct></RltdPties>
 <RltdAgts><CdtrAgt><FinInstnId><Othr><Id>0100</Id></Othr></FinInstnId></CdtrAgt></RltdAgts>
 <RmtInf><Strd><CdtrRefInf><Ref>VS:555</Ref></CdtrRefInf></Strd></RmtInf></TxDtls></NtryDtls></Ntry>
<Ntry><Amt Ccy="CZK">300.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>BOOK</Sts><BookgDt><Dt>2026-03-17</Dt></BookgDt>
 <NtryDtls><TxDtls><AmtDtls><TxAmt><Amt Ccy="CZK">100.00</Amt></TxAmt></AmtDtls></TxDtls>
 <TxDtls><AmtDtls><TxAmt><Amt Ccy="CZK">200.00</Amt></TxAmt></AmtDtls></TxDtls></NtryDtls></Ntry>
<Ntry><Amt Ccy="CZK">9.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>PDNG</Sts><BookgDt><Dt>2026-03-18</Dt></BookgDt></Ntry>
</Stmt></BkToCstmrStmt></Document>"""


def test_camt053():
    txs = parse_bank_file(CAMT, "vypis.xml")
    assert [t["amount"] for t in txs] == [2500.0, 1250.5, 100.0, 200.0]  # hromadný zápis rozepsán, čekající vynechán
    one(txs[0], date="2026-03-15", is_credit=True, variable_symbol="12", specific_symbol="7",
        counter_account="19-2000145399/0800", message="Eva Ukázková - Byt 12")
    one(txs[1], date="2026-03-16", is_credit=False, variable_symbol="555", counter_account="35-123456/0100")


def test_camt_damaged_or_with_entities_is_rejected():
    assert parse_bank_file('<Document><BkToCstmrStmt>', "x.xml") == []
    assert parse_bank_file('<!DOCTYPE a [<!ENTITY b "c">]><Document><BkToCstmrStmt/></Document>', "x.xml") == []


def test_mt940():
    text = ("{1:F01}{4:\r\n:20:VYPIS\r\n:25:0100/2000145399\r\n:28C:3/1\r\n:60F:C260314CZK1000,00\r\n"
            ":61:2603150315C2500,00NTRFNONREF\r\n:86:051?00Platba?20VS:0000000012 SS:7?21 Byt 12\r\n?300800?3119-2000145399?32Eva Ukázková\r\n"
            ":61:2512310102D1250,5NTRF//X\r\n:86:Záloha 35-123456/0100 VS 555\r\n:62F:C260316CZK2249,50\r\n-}")
    txs = parse_bank_file(text, "vypis.sta")
    assert len(txs) == 2
    one(txs[1], date="2026-03-15", amount=2500.0, is_credit=True, variable_symbol="12", specific_symbol="7",
        counter_account="19-2000145399/0800")
    # valuta 31. 12. 2025, zaúčtováno 2. 1. → rok 2026
    one(txs[0], date="2026-01-02", amount=1250.5, is_credit=False, variable_symbol="555", counter_account="35-123456/0100")


def test_amounts_dates_symbols():
    assert parse_amount("1.234,50 Kč") == 1234.5 and parse_amount("\u22121\u00a0000,5") == -1000.5
    assert parse_amount("39,00-") == -39.0 and parse_amount("CZK 5") == 5.0
    assert parse_amount("1. vklad") is None and parse_amount("") is None
    assert parse_date("5. 1. 2026") == parse_date("2026-01-05T10:00") == parse_date("20260105") == parse_date("05/01/26") == "2026-01-05"
    assert parse_date("31.02.2026") == "" and parse_date("Celkem") == ""
    assert find_symbol("platba VS: 0012/2", "VS") == "12" and find_symbol("Evs 12", "VS") == ""
    assert symbol_list("0101, 2024 005;") == ["101", "2024005"]


@pytest.mark.parametrize("raw, word", [(b"PK\x03\x04xxxx", "Excel"), (b"%PDF-1.7 xxx", "PDF")])
def test_unsupported_files_say_what_to_do(client, raw, word):
    r = client.post("/api/bank/preview", json={"content": "x", "filename": "v", "base64_content": base64.b64encode(raw).decode()})
    assert r.status_code == 400 and word in r.json()["detail"] and "GPC" in r.json()["detail"]


def test_utf16_file(client):
    raw = CSV_VARIANTS["smer"].encode("utf-16")
    r = client.post("/api/bank/preview", json={"content": "", "filename": "v.csv", "base64_content": base64.b64encode(raw).decode()})
    assert r.status_code == 200 and r.json()["total_items"] == 2
