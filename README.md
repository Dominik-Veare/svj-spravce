# SVJ Správce

Program pro předsedu nebo výbor společenství vlastníků jednotek: platby vlastníků, výdaje, vyúčtování služeb, účetnictví, shromáždění, revize a dokumenty na jednom místě. Běží ve Windows na vašem počítači a data nikam neposílá.

Hodí se pro dům s libovolným počtem jednotek a s účtem u kterékoli české banky.

> Program nenahrazuje účetní ani právníka. Lhůty a postupy si ověřte ve stanovách svého SVJ.

---

## ⬇️ Instalace

1. Na stránce [Releases](../../releases/latest) stáhněte `SVJ-Spravce-instalace-….exe` a spusťte ho. Práva správce nejsou potřeba.
2. Instalátor není digitálně podepsaný. Když Windows zobrazí „Systém Windows ochránil váš počítač“, zvolte **Další informace → Přesto spustit**.

Funguje ve Windows 10 a 11 (64 bitů) s Microsoft Edge WebView2, který ve většině počítačů už je. Novou verzi nainstalujte přes starou.

Data jsou ve složce `%LOCALAPPDATA%\SVJ Spravce\data`. Otevřete ji z nabídky Start: **SVJ Správce → Složka s daty**. Při aktualizaci ani odinstalaci se nemažou.

---

## 🏁 Začínáme

1. **Nastavení → Údaje společenství:** zadejte IČO a načtěte název a adresu z ARES. Doplňte číslo účtu SVJ.
2. **Nastavení → Předseda a statutární orgán:** zvolte předsedu nebo výbor. Podle toho se podepisují pozvánky, zápisy a výzvy.
3. **Byty a vlastníci:** přidejte jednotky s plochou a vlastníkem. Podíl na společných částech opište z prohlášení vlastníka.
4. **Symboly a účty pro párování plateb** (dole na stejné obrazovce): vyplňte variabilní symboly, nebo je nechte doplnit podle vzoru.
5. **Platby:** nastavte měsíční předpisy.
6. **Platby → Import z banky:** nahrajte výpis a zkontrolujte přiřazení.

### Které výpisy umí přečíst

| Formát | Poznámka |
|---|---|
| GPC (ABO) | Nabízí ho většina českých bank. Nejspolehlivější volba. |
| XML (camt.053) | Mezinárodní formát ISO 20022. |
| CSV | Sloupce se poznají podle názvu, na pořadí a bance nezáleží. |
| MT940 | Formát SWIFT. |
| Vložený text | Řádky zkopírované z internetového bankovnictví. |

Excel a PDF program nečte.

### Jak se pozná, komu platba patří

1. Vaše vlastní pravidla (Nastavení → Pravidla párování).
2. Symbol bytu. Hledá se ve variabilním i specifickém symbolu a jeden byt může mít symbolů víc.
3. Účet, ze kterého platba přišla.
4. Příjmení vlastníka, když je shoda jednoznačná a částka odpovídá předpisu.

Platba za víc měsíců (čtvrtletní, roční, doplacení dluhu) se rozepíše na nejstarší nezaplacené měsíce. Platba za víc bytů se rozdělí podle předpisů. Nic se nezapíše, dokud náhled nepotvrdíte.

---

## 🚀 Spuštění ze zdrojových kódů
**`spustit.bat`** otevře aplikaci ve vlastním okně, bez prohlížeče. Zavřením okna se ukončí.

- Sestavená aplikace je `aplikace\SVJ-Spravce\SVJ-Spravce.exe` a nepotřebuje Python. Můžete si na ni vytvořit zástupce na ploše.
- Sestavíte ji souborem **`build_exe.bat`** (potřebuje Python 3.12 s prostředím `.venv` a Node.js; prostředí připraví první spuštění `spustit.bat`). Po změně kódu sestavení zopakujte. Data se nebalí, zůstávají v této složce.
- `spustit.bat` spustí `.exe`, a pokud ještě není sestavený, spustí aplikaci ze zdrojových kódů přes Python (a doinstaluje knihovny).
- Vyžaduje Windows 10/11 s Microsoft Edge WebView2 (ve Windows 11 je součástí systému).
- Data takto spuštěné aplikace zůstávají v souboru `svj_data.db` v této složce, při každém spuštění se vytvoří záloha databáze i příloh do `zalohy/` (viz [Zálohy](#6--bezpečnost-a-lokální-zálohy)). Chyby se zapisují do `logs/aplikace.log`.
- Vyzkoušení na vymyšlených datech (skutečná data zůstanou stranou): `.venv\Scripts\python backend\tests\run_demo.py` spustí server na http://127.0.0.1:8765, s `--okno` okno aplikace.
- Pro vývoj frontendu: backend `uvicorn main:app --port 8420` ve složce `backend/` a `npm run dev` ve `frontend/`.

---

## 🏛️ Hlavní funkce programu

### 1. 📊 Nástěnka (Dashboard)
- **Rychlý semafor plateb aktuálního měsíce** pro všechny byty (zelená = uhrazeno, červená = neuhrazeno).
- **Výdaje předsedy k proplacení**: Přehled nákupů, které předseda hradil ze svých peněz a čekají na vyrovnání z účtu SVJ, s tlačítkem **„Proplatit z účtu SVJ“**.
- Stav fondu oprav a celoroční příjmy vs. náklady domu.

### 2. 🏠 Evidence bytů a vlastníků
- Číslo bytu, podlaží, podlahová plocha ($m^2$).
- **Podíl na společných částech** z prohlášení vlastníka. Dokud ho nemají vyplněný všechny jednotky, počítá se podle podlahové plochy.
- Počet nahlášených osob (klíčové pro rozúčtování vody).
- Jméno, telefon, e-mail, variabilní symbol a **bankovní účet pro vracení přeplatků z vyúčtování**.

### 3. 💳 Předpisy záloh & Celoroční matice plateb
- **Předpis platí i v dalších letech**, dokud ho nezměníte; u převzatého předpisu je uvedeno, z kterého roku pokračuje. Ukončuje se nulovým předpisem.
- **Měsíční rozpis předpisů**: Fond oprav, Elektřina společných prostor, Vodné a stočné, Správa a údržba.
- **Kalkulátor fondu oprav**: Možnost hromadného nastavení sazby (např. 25 Kč/$m^2$).
- **Matice 12 měsíců**:
  - Přehledná tabulka od ledna do prosince pro všechny byty.
  - **Zápis úhrady jedním kliknutím** dle platného předpisu.
  - Okamžitý přehled nedoplatků a přeplatků za celý rok.

### 4. 🧾 Náklady, faktury a výdaje předsedy
- Evidence veškerých nákladů domu:
  - **Elektřina společných prostor** (zálohy a faktury dodavatele).
  - **Vodné a stočné** (zálohy a faktury vodárny).
  - **Revize a kontroly** (kominík, elektro, hasiči).
  - **Pojištění domu**.
  - **Drobné opravy a nákupy** (žárovky, zámky, sůl na chodník).
- Rozlišení: **Hrazeno z účtu SVJ** vs. **Hrazeno předsedou v hotovosti/kartou**.
- Proplácení výdajů předsedovi se záznamem data transakce.
- **Převody na účet předsedy** import z banky zapisuje jako proplacení jeho výdajů (podle jména nebo účtu z Nastavení).
- **Proplaceno víc, než byl náklad**: do nákladů vstoupí jen skutečná částka, rozdíl je dluh předsedy a jeho vratka není příspěvek vlastníka.

### 5. 📑 Roční vyúčtování služeb a tiskové sestavy
- Automatický rozpočet skutečných ročních nákladů mezi byty. Klíč zvolíte u každého výdaje, výchozí je:
  - Elektřina: dle podlahové plochy ($m^2$).
  - Vodné a stočné: dle počtu nahlášených osob.
  - Ostatní náklady (opravy, revize, pojištění, poplatky): z fondu oprav, do služeb se nepřeúčtovávají.
  - Dále lze volit spoluvlastnický podíl nebo rovný díl na každý byt.
- Porovnání **skutečných nákladů jednotky s uhrazenými zálohami** $\rightarrow$ přesný výpočet **přeplatku k vrácení** nebo **nedoplatku k úhradě**.
- **Tiskový protokol pro každý byt (PDF / tiskárna)**:
  - Oficiální listina formátu A4 připravená k podpisu předsedy i vlastníka s platebními údaji.

- **Roční vypořádání záloh v účetnictví** (automaticky k 31. 12., v pohledu „Celý rok“ a u uzavřených let):
  - zálohy zaplacené dodavatelům energií a vody přejdou z účtu 314 do nákladů (502),
  - nedoplatky z vyúčtování služeb přejdou z účtu 324 na pohledávky za byty (311),
  - přeplatky zůstávají na účtu 324, dokud je nevrátíte (ruční interní doklad 324 / 221) nebo nepřevedete do dalšího roku.

### 6. 🔒 Bezpečnost a lokální zálohy
- Všechna data jsou uložena výhradně na vašem počítači v souboru `svj_data.db`.
- **Automatická záloha při spuštění**: `zalohy/svj_data-*.db` (posledních 30) a `zalohy/archiv/` (všechny přílohy, i později smazané).
- **Druhá kopie na jiném místě** (Nastavení → Zálohování): externí disk nebo složka OneDrive / Google Disku. Data se ukládají do podsložky `SVJ-Spravce-zaloha`. Když se kopie nedaří déle než 14 dní, aplikace na to upozorní.
- **Obnova po ztrátě počítače**: zavřete aplikaci, nejnovější `svj_data-*.db` zkopírujte do složky s daty jako `svj_data.db` a složku `archiv` vedle ní.
- Tlačítko pro **export kompletní zálohy** do souboru JSON kdykoliv jedním kliknutím.
- Možnost obnovy ze zálohy.

### 7. 🧭 Ovládání a vzhled
- **Postranní panel** má všechny moduly na jeden klik. Číslo u modulu říká, kolik věcí tam čeká na vyřízení. Panel jde sbalit na ikony, v menším okně se zúží sám.
- **Přehled** ukazuje stav účtu a fondu oprav, kdo tento měsíc zaplatil a seznam *Co je potřeba vyřídit*. Klik na položku otevře správnou obrazovku.
- **Ctrl+K** otevře rychlé hledání modulů a akcí, například „dluž“ nebo „zapsat platbu“. Diakritika není potřeba.
- **Esc** zavírá okna. Klik mimo okno nic nezavře, takže se neztratí rozepsaný formulář.
- **Tmavý režim** se přepíná dole v panelu a aplikace si volbu pamatuje. Tiskové sestavy a PDF jsou vždy na bílém papíru.

### 8. 🏛️ Propojení s registrem ARES (MFČR)
- V části *Nastavení → Údaje společenství* stačí zadat IČO a kliknout na **„Načíst z ARES“**.
- Program sám dotáhne oficiální název SVJ a adresu sídla přímo ze státního registru.

### 9. 🛡️ Zákonné revize, kontroly a termíny
- Evidence povinných revizí: **elektroinstalace, hromosvod, komíny, hasicí přístroje, plyn a kotle**.
- **Automatický výpočet příštího termínu** revize dle nastaveného intervalu nebo revizní zprávy.
- **Semafor revizí na Nástěnce**: okamžité upozornění na blížící se termíny (do 60 dní) a prošlé revize.
- **Evidence a řešení závad**: termíny pro odstranění závad z revizních zpráv s tlačítkem pro vyřešení.
- **Přikládání PDF zpráv a fotografií** přímo k jednotlivým revizím.
- Možnost přímého propojení revize s fakturou ve Výdajích.

---

## 📄 Licence

[MIT](LICENSE). Program můžete volně používat, upravovat i šířit. Je bez záruky.
