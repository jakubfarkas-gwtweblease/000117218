# hyper

Rýchly slučkový scanner na **iPhone + bicykle**, iba **ZADARMO**, okruh PSČ 81105.
Samostatný bot, s ostatnými scannermi nezdieľa nič.

## Ako beží
- Jeden GitHub Actions beh sa **zapne raz** a vnútri točí slučku: sken → pošli → 10 s pauza → znova.
- Beh sa po **4h 15m** sám ukončí, `cron-job.org` ho každé **4h** spustí nanovo → 15 min prekrytie, nula diery.
- Videné inzeráty drží **len v pamäti** počas behu — dva prekryté behy nemajú spoločný stav, takže sa nemôžu biť.
- Notifikuje iba **dnešné** inzeráty (SK čas).

## Filtre
- Pozitívny: názov musí obsahovať produkt (iphone / bicykel…).
- Pozičný: príslušenstvo (obal, kábel, prilba, duša…) preč, ak stojí pred produktom.
- Tvrdý blok: replika / kópia / fake / iCloud.
- Cena: iba zadarmo (0 €, Zadarmo, Za odvoz, prázdne).

## Ladiace konštanty (hore v `scan.py`)
- `SLEEP_BETWEEN_CYCLES` — pauza medzi skenmi (default 10 s). Nižšie = riziko IP banu z Bazosu.
- `MAX_RUNTIME` — dĺžka behu (default 4h15m)
- `SEARCH_QUERIES` — čo sa hľadá (default iphone, bicykel)

## Setup
1. **@BotFather → /newbot** → nový `TELEGRAM_TOKEN`. Napíš novému botovi **Start**, inak ti nesmie písať.
2. `CHAT_ID` je **rovnaké** ako pri ostatných botoch (tvoje Telegram user ID, nie ID bota).
3. Repo → Settings → Secrets and variables → Actions: `TELEGRAM_TOKEN`, `CHAT_ID`.
4. `cron-job.org`: rovnaký request ako pri FLIP, len URL `.../workflows/hyper.yml/dispatches` a interval **každé 4 hodiny**.
5. Prvý štart: `gh workflow run hyper.yml`.

## Známy kompromis
Pri reštarte každé ~4h môže znova pingnúť dnešné stále-aktívne zadarmo inzeráty (nová pamäť ich vidí prvýkrát).
Pri scope „zadarmo + dnešné" je to rádovo 0-2 správy. Ak by prekážalo, rieši sa poriadnou git perzistenciou stavu (nie tichom pri štarte — to má dieru na cold-starte).
