"""Import bankovních výpisů – dekódování, párování pohybů s byty/náklady a zaúčtování.

Moduly:
  decode.py     – dekódování vstupu (base64, UTF-8 / UTF-16 / Windows-1250 / ISO-8859-2),
  analyze.py    – párování pohybů (pravidla → VS bytu / účet / jméno vlastníka → dodavatelé → neidentifikováno),
  categories.py – odhad kategorie nákladu a klíčová slova dodavatelů,
  duplicates.py – detekce duplicit proti již zaúčtovaným záznamům,
  commit.py     – zaúčtování schválených položek (commit_bank_items),
  common.py     – parsování data a měsíční předpisy bytů.
V kódu nejsou žádné konkrétní osoby, účty ani částky – vše se bere z DB.
"""
from .analyze import analyze_bank_transactions
from .commit import commit_bank_items
from .common import PrescriptionLookup
from .decode import decode_statement_content, UnsupportedStatement

__all__ = ["analyze_bank_transactions", "commit_bank_items", "decode_statement_content", "UnsupportedStatement", "PrescriptionLookup"]
