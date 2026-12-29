"""Účetní výkazy ve zkráceném rozsahu dle vyhl. 504/2002 Sb.: výkaz zisku a ztráty, rozvaha a příloha."""
from typing import Any, Dict


def income_statement(ledger_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Výkaz zisku a ztráty (Příloha č. 2 vyhl. 504/2002 Sb.)."""
    cost_501 = ledger_map["501"]["closing_balance"]
    cost_502 = ledger_map["502"]["closing_balance"]
    cost_511 = ledger_map["511"]["closing_balance"]
    cost_518 = ledger_map["518"]["closing_balance"]
    cost_549 = ledger_map["549"]["closing_balance"]

    costs_a_i = round(cost_501 + cost_502 + cost_511 + cost_518, 2)
    costs_a_iv = round(cost_549, 2)
    total_costs = round(costs_a_i + costs_a_iv, 2)

    rev_649 = ledger_map["649"]["closing_balance"]
    total_revenues = round(rev_649, 2)
    profit_loss = round(total_revenues - total_costs, 2)

    a_i_children = [
        {"account": "501", "name": "Spotřeba materiálu a drobného vybavení", "amount": cost_501},
    ]
    if abs(cost_502) >= 0.01:
        a_i_children.append({"account": "502", "name": "Spotřeba energie a vody společných prostor", "amount": cost_502})
    a_i_children.extend([
        {"account": "511", "name": "Opravy a udržování společných částí domu", "amount": cost_511},
        {"account": "518", "name": "Ostatní služby (revize, posudky, správa)", "amount": cost_518},
    ])

    return {
        "legal_form": "dle § 3a a Přílohy č. 2 vyhlášky č. 504/2002 Sb. (v Kč s přesností na haléře)",
        "expenses_lines": [
            {
                "code": "A.I.",
                "name": "Spotřebované nákupy a nakupované služby celkem",
                "amount": costs_a_i,
                "children": a_i_children
            },
            {
                "code": "A.IV.",
                "name": "Ostatní náklady",
                "amount": costs_a_iv,
                "children": [
                    {"account": "549", "name": "Jiné ostatní náklady (bankovní poplatky a pojištění)", "amount": cost_549},
                ]
            }
        ],
        "revenues_lines": [
            {
                "code": "B.II.",
                "name": "Přijaté příspěvky a jiné ostatní výnosy (čerpání dlouhodobých záloh na správu)",
                "amount": total_revenues,
                "children": [
                    {"account": "649", "name": "Zúčtování čerpání dlouhodobých záloh (fondu oprav)", "amount": rev_649},
                ]
            }
        ],
        "total_expenses": total_costs,
        "total_revenues": total_revenues,
        "profit_before_tax": profit_loss,
        "income_tax": 0.0,
        "profit_after_tax": profit_loss
    }


def balance_sheet(ledger_map: Dict[str, Dict[str, Any]], svj: dict, year: int,
                  apt_receivables: float, apt_overpayments: float, profit_loss: float) -> Dict[str, Any]:
    """Rozvaha (bilance) ve zkráceném rozsahu (Příloha č. 1 vyhl. 504/2002 Sb.)."""
    # Počáteční stav k 1. 1. {year}
    op_221 = round(ledger_map["221"]["opening_debit"] - ledger_map["221"]["opening_credit"], 2)
    op_314 = round(ledger_map["314"]["opening_debit"] - ledger_map["314"]["opening_credit"], 2)
    # 311 se otevírá po bytech: strana MD = nedoplatky, strana D = přeplatky (stejně jako konečný stav)
    op_311_receivables = ledger_map["311"]["opening_debit"]
    op_311_overpayments = ledger_map["311"]["opening_credit"]
    op_315 = round(ledger_map["315"]["opening_debit"] - ledger_map["315"]["opening_credit"], 2)
    op_receivables = round(op_314 + op_311_receivables + op_315, 2)
    op_assets_total = round(op_receivables + op_221, 2)

    op_901 = round(ledger_map["901"]["opening_credit"] - ledger_map["901"]["opening_debit"], 2)
    op_955 = round(ledger_map["955"]["opening_credit"] - ledger_map["955"]["opening_debit"], 2)
    op_324 = round(ledger_map["324"]["opening_credit"] - ledger_map["324"]["opening_debit"], 2)
    op_325 = round(ledger_map["325"]["opening_credit"] - ledger_map["325"]["opening_debit"], 2)
    op_short_liab = round(op_324 + op_325 + op_311_overpayments, 2)
    op_liabilities_total = round(op_901 + op_955 + op_short_liab, 2)

    # Konečný stav k 31. 12. {year}
    bal_221 = ledger_map["221"]["closing_balance"]
    bal_314 = ledger_map["314"]["closing_balance"]
    bal_315 = ledger_map["315"]["closing_balance"]
    bal_324 = ledger_map["324"]["closing_balance"]
    bal_325 = ledger_map["325"]["closing_balance"]
    bal_901 = ledger_map["901"]["closing_balance"]
    bal_955 = ledger_map["955"]["closing_balance"]

    assets_receivables = round(apt_receivables + bal_314 + bal_315, 2)
    assets_cash = round(bal_221, 2)
    assets_total = round(assets_receivables + assets_cash, 2)

    equity_total = round(bal_901 + profit_loss, 2)
    long_term_liabilities = round(bal_955, 2)
    short_term_liabilities = round(bal_324 + bal_325 + apt_overpayments, 2)
    liabilities_total = round(equity_total + long_term_liabilities + short_term_liabilities, 2)

    return {
        "legal_form": "dle § 3a a Přílohy č. 1 vyhlášky č. 504/2002 Sb. (v Kč s přesností na haléře)",
        "opening_date": f"1. 1. {year}",
        "as_of_date": f"31. 12. {year}",
        "assets": [
            {
                "code": "A.",
                "name": "Stálá aktiva celkem",
                "opening_amount": 0.0,
                "amount": 0.0,
                "note": "Společné části domu jsou ve spoluvlastnictví vlastníků jednotek, nikoliv v majetku SVJ.",
                "children": []
            },
            {
                "code": "B.",
                "name": "Krátkodobá aktiva celkem",
                "opening_amount": op_assets_total,
                "amount": assets_total,
                "children": [
                    {
                        "code": "B.II.",
                        "name": "Pohledávky - Poskytnuté provozní zálohy dodavatelům energií (účet 314, 311, 315)",
                        "opening_amount": op_receivables,
                        "amount": assets_receivables,
                        "items": [
                            {"account": "314", "name": "Poskytnuté provozní zálohy dodavatelům energií a vody", "opening_amount": op_314, "amount": bal_314},
                            {"account": "311", "name": "Pohledávky za vlastníky jednotek (nedoplatky záloh)", "opening_amount": op_311_receivables, "amount": apt_receivables},
                        ]
                    },
                    {
                        "code": "B.III.",
                        "name": "Krátkodobý finanční majetek - Běžný účet (účet 221)",
                        "opening_amount": op_221,
                        "amount": assets_cash,
                        "items": [
                            {"account": "221", "name": f"Běžný účet v bance ({svj.get('bank_account') or 'účet neuveden'})", "opening_amount": op_221, "amount": bal_221},
                        ]
                    }
                ]
            }
        ],
        "liabilities": [
            {
                "code": "A.",
                "name": "Vlastní jmění celkem (účet 901 + výsledek hospodaření)",
                "opening_amount": op_901,
                "amount": equity_total,
                "children": [
                    {
                        "code": "A.I.",
                        "name": "Jmění",
                        "opening_amount": op_901,
                        "amount": bal_901,
                        "items": [
                            {"account": "901", "name": "Vlastní jmění SVJ", "opening_amount": op_901, "amount": bal_901}
                        ]
                    },
                    {
                        "code": "A.II.",
                        "name": "Výsledek hospodaření",
                        "opening_amount": 0.0,
                        "amount": profit_loss,
                        "items": [
                            {"account": "HV", "name": "Výsledek hospodaření běžného účetního období", "opening_amount": 0.0, "amount": profit_loss}
                        ]
                    }
                ]
            },
            {
                "code": "B.",
                "name": "Cizí zdroje celkem",
                "opening_amount": round(op_955 + op_short_liab, 2),
                "amount": round(long_term_liabilities + short_term_liabilities, 2),
                "children": [
                    {
                        "code": "B.II.",
                        "name": "Dlouhodobé závazky - Dlouhodobé zálohy na správu / Fond oprav (účet 955)",
                        "opening_amount": op_955,
                        "amount": long_term_liabilities,
                        "items": [
                            {"account": "955", "name": "Dlouhodobé přijaté zálohy na správu domu (Fond oprav)", "opening_amount": op_955, "amount": bal_955}
                        ]
                    },
                    {
                        "code": "B.III.",
                        "name": "Krátkodobé závazky (účty 321, 324, 325, 389)",
                        "opening_amount": op_short_liab,
                        "amount": short_term_liabilities,
                        "items": [
                            {"account": "324", "name": "Přijaté krátkodobé zálohy na služby", "opening_amount": op_324, "amount": bal_324},
                            {"account": "311", "name": "Přeplatky příspěvků od vlastníků jednotek", "opening_amount": op_311_overpayments, "amount": apt_overpayments},
                            {"account": "325", "name": "Ostatní závazky (neproplacené výdaje předsedy / vyúčtování)", "opening_amount": op_325, "amount": bal_325},
                        ]
                    }
                ]
            }
        ],
        "opening_assets_total": op_assets_total,
        "assets_total": assets_total,
        "opening_liabilities_total": op_liabilities_total,
        "liabilities_total": liabilities_total
    }


def _fmt_cz(val: float) -> str:
    return f"{val:,.2f}".replace(",", " ").replace(".", ",")


def annex(ledger_map: Dict[str, Dict[str, Any]], svj: dict, year: int, start_year: int, start_date: str,
          apartments_count: int, expenses,
          year_closed: bool = False) -> Dict[str, Any]:
    """Příloha v účetní závěrce (zkrácený rozsah dle § 30 vyhl. 504/2002 Sb.)."""
    bal_221 = ledger_map["221"]["closing_balance"]
    bal_314 = ledger_map["314"]["closing_balance"]
    rf_opening = ledger_map["955"]["opening_credit"] - ledger_map["955"]["opening_debit"]
    rf_added = ledger_map["955"]["turnover_credit"]
    rf_used = ledger_map["955"]["turnover_debit"]
    rf_closing = ledger_map["955"]["closing_balance"]
    compiled_date_str = f"15. 1. {year + 1}"

    surplus_mode = (svj.get("surplus_handling") or "refund")
    surplus_ref = (svj.get("surplus_resolution_ref") or "").strip()

    return {
        "title": f"Příloha v účetní závěrce za rok {year} (ve zkráceném rozsahu)",
        "legal_basis": "Sestaveno dle § 3a a § 30 odst. 7 vyhlášky č. 504/2002 Sb. pro mikro účetní jednotku",
        "compiled_date": compiled_date_str,
        "period_text": (
            f"Od {int(start_date.split('-')[2])}. {int(start_date.split('-')[1])}. {year} do 31. 12. {year}"
            if year == start_year else f"Od 1. 1. {year} do 31. 12. {year}"
        ),
        "svj_identification": {
            "name": svj.get("name") or "Společenství vlastníků jednotek",
            "ico": svj.get("ico") or "Neuvedeno",
            "address": svj.get("address") or "",
            "chairman_name": svj.get("chairman_name") or "",
            "bank_account": svj.get("bank_account") or "",
            "bank_name": svj.get("bank_name") or "",
            "apartments_count": apartments_count
        },
        "repair_fund_table": {
            "opening_balance": round(rf_opening, 2),
            "prescribed_additions": round(rf_added, 2),
            "used_for_admin_and_repairs": round(rf_used, 2),  # bez nákladů krytých zálohami na služby (324)
            "used_for_services": 0.0,
            "total_used": round(rf_used, 2),
            "closing_balance": round(rf_closing, 2),
            "bank_coverage_221": round(bal_221, 2),
            "advances_coverage_314": round(bal_314, 2),
            "coverage_note": (
                f"Z konečného zůstatku dlouhodobých záloh ({_fmt_cz(rf_closing)} Kč) je částka {_fmt_cz(bal_221)} Kč uložena na bankovním účtu SVJ (účet 221) "
                f"a částka {_fmt_cz(bal_314)} Kč je vázána v uhrazených provozních zálohách u dodavatelů energií a vody pro společné prostory (účet 314) do doby jejich ročního vyúčtování."
                if abs(bal_314) >= 0.005 else
                f"Konečný zůstatek dlouhodobých záloh činí {_fmt_cz(rf_closing)} Kč. Na bankovním účtu SVJ (účet 221) je uloženo {_fmt_cz(bal_221)} Kč. "
                f"Zálohy zaplacené dodavatelům energií a vody jsou k rozvahovému dni zúčtovány do nákladů (účet 314 má nulový zůstatek)."
            )
        },
        "services_summary": {
            "total_services_cost": round(sum(float(e["amount"]) for e in expenses if e.get("category") in ("electricity", "water")), 2),
            "electricity_cost": round(sum(float(e["amount"]) for e in expenses if e.get("category") == "electricity"), 2),
            "water_cost": round(sum(float(e["amount"]) for e in expenses if e.get("category") == "water"), 2)
        },
        "declarations": [
            "Společenství vlastníků jednotek (SVJ) je právnickou osobou založenou za účelem zajišťování správy domu a pozemku dle zákona č. 89/2012 Sb., občanský zákoník.",
            "Účetní jednotka splňuje kritéria mikro účetní jednotky dle § 1b odst. 1 zákona č. 563/1991 Sb., o účetnictví (aktiva nedosahují 9 mil. Kč, roční obrat nedosahuje 18 mil. Kč, počet zaměstnanců je 0) a sestavuje účetní závěrku ve zkráceném rozsahu.",
            "Průměrný přepočtený počet zaměstnanců v účetním období činil 0. Členům statutárního orgánu (předsedovi SVJ) nebyly v účetním období vyplaceny žádné funkční odměny ani poskytnuty zápůjčky či úvěry.",
            "Veškeré náklady na správu domu a pozemku (účtová třída 5) jsou plně kryty zúčtováním tvorby a čerpání dlouhodobé zálohy na správu domu (účet 955 souvztažně s výnosovým účtem 649), u služeb rozúčtovaných vlastníkům zúčtováním přijatých záloh na služby (účet 324). Výsledek hospodaření činí 0 Kč.",
            "Příspěvky vlastníků jednotek na správu domu a pozemku (dlouhodobé zálohy, fond oprav – účet 955) se vlastníkům nevrací; nevyčerpaný zůstatek přechází do následujícího účetního období.",
            (
                f"Výsledek ročního vyúčtování záloh na služby se dle zákona č. 67/2013 Sb. převádí do následujícího období na základě dohody / usnesení ({surplus_ref or 'odkaz na usnesení není vyplněn'})."
                if surplus_mode == "carry_over" else
                "Přeplatky záloh na služby se dle zákona č. 67/2013 Sb. vlastníkům vracejí do 4 měsíců od doručení vyúčtování; nedoplatky jsou vlastníci povinni ve stejné lhůtě uhradit."
            ),
            "Příjmy SVJ tvoří výhradně příspěvky vlastníků jednotek na správu domu a zálohy na služby, které dle § 18 odst. 2 písm. f) zákona č. 586/1992 Sb., o daních z příjmů, nejsou předmětem daně. Dle § 38mb zákona o daních z příjmů nevzniká SVJ povinnost podat daňové přiznání k dani z příjmů právnických osob.",
            (
                "Zálohy hrazené dodavatelům na spotřebu elektrické energie a vodného/stočného jsou v průběhu roku účtovány na účtu 314. K 31. 12. se zálohy zaplacené v daném roce (po odečtení vratek) zúčtují do nákladů (účet 502) souvztažně s čerpáním dlouhodobé zálohy na správu domu (účty 955 / 649) nebo se zúčtováním přijatých záloh na služby (účty 324 / 649), shodně s ročním vyúčtováním vlastníkům. Doplatek nebo přeplatek z vyúčtovací faktury dodavatele se účtuje v roce, ve kterém byl zaplacen nebo přijat."
                if year_closed else
                f"Zálohy hrazené dodavatelům na spotřebu elektrické energie a vodného/stočného ve společných prostorách domu jsou v průběhu roku účtovány jako poskytnuté provozní zálohy na účtu 314 (v rozvaze vykázány v položce B.II. Pohledávky ve výši {_fmt_cz(bal_314)} Kč). Po obdržení konečné vyúčtovací faktury od dodavatelů je skutečná spotřeba zúčtována do nákladů SVJ (účet 502) souvztažně s čerpáním dlouhodobé zálohy na správu domu (účty 955 / 649) a případný přeplatek či nedoplatek je vypořádán s dodavatelem přes běžný účet SVJ (účet 221)."
            ),
            f"Okamžikem sestavení účetní závěrky dle § 18 odst. 2 zákona o účetnictví je {compiled_date_str}."
        ]
    }
