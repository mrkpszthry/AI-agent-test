# AI-agent-test: közös ügynök

Egy ügynök, amelyben a **Claude Opus 5.6** és a **GPT-6.3 Astra** együtt dolgozik, átnézi egymás munkáját, és
átveszi egymás bevált módszereit. A jövőbeli feladatokhoz hasznos skilleket magától gyűjti.

## Hogyan dolgoznak együtt?

1. **Besorolás:** az ügynök eldönti, milyen jellegű és mennyire nehéz a kérés.
2. **Egyszerű kérés:** az a modell válaszol, amelyik az ilyen feladatokban eddig jobb volt. Ha nem elérhető, a másik
   átveszi.
3. **Nehéz kérés:** mindkettő külön megoldja, majd név nélkül összehasonlítják a két megoldást. A jobbnak ítélt modell
   a kettő erősségeiből összeállítja a közös választ.
4. **Tanulás:** a jobbik megoldás módszerét feljegyzik (`data/tanulsagok.md`), és ezt később mindkettő megkapja. A
   pontszámok alapján az is változik, melyik modell milyen feladatot kap.

Maguk a modellek nem változnak: a közös tudás a tanulságokban, a pontszámokban és a skillekben gyűlik.

## Skillek

Naponta az első indításkor az ügynök letölti a `forrasok.txt` fájlban felsorolt GitHub-repók skilljeit. Ha van köztük
új, mindkét modell válogat belőlük, és megkérdez, mit telepítsen. Munka közben is javasolhat hozzá illő skillt.

- Telepíteni csak a jóváhagyásoddal tud, mert a nyilvános skillek között kártékonyak is vannak.
- Csak a skill szöveges útmutatóját veszi át, a mellékelt programokat nem. Az ezekre épülő skillek ezért csak részben
  működnek.
- Pluginból is csak a benne lévő skilleket tudja átvenni, ha a plugin repóját felveszed a `forrasok.txt` fájlba.
- A telepített skillek a `data/skills` mappában vannak. Törléshez töröld a fájlt.

## Indítás Windowson

API-kulcs és külön díj nem kell hozzá: a meglévő **Claude Pro** és **ChatGPT Plus** előfizetésed keretét használja, a
két cég hivatalos programján (Claude Code és Codex) keresztül.

1. Telepíts Python 3.11-et vagy újabbat, ha még nincs.
2. Kattints duplán az `inditas.bat` fájlra. Ha hiányzik a Claude Code vagy a Codex, az `I` billentyűre telepíti.
3. Első alkalommal megnyílik a böngésző: lépj be a Claude-, majd a ChatGPT-fiókodba.

Linuxon és macOS-en előbb telepítsd a [Claude Code-ot](https://code.claude.com/docs/en/setup) és a
[Codexet](https://developers.openai.com/codex/cli), majd:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python -m duo
```

## Használat

Írd be a kérésed magyarul. A fontosabb parancsok:

| Parancs | Mit csinál? |
|---|---|
| `/duo <kérés>` | Mindkét modell dolgozik rajta |
| `/opus <kérés>`, `/astra <kérés>` | Csak az egyik válaszol |
| `/jo`, `/rossz` | Értékeled az utolsó választ, ha egyetlen modell adta |
| `/hosszu` | Több soros szöveg beillesztése |
| `/gyujtes` | Új skillek keresése most |
| `/allapot` | Mai fogyasztás, pontszámok, skillek, tanulságok |
| `/segitseg` | Az összes parancs |

Az ügynök a `munka` mappában olvas és ír szövegfájlokat. Ide tedd, amivel dolgoznia kell.

## Keret és költség

- Előfizetéssel a hívások a csomagjaid keretéből mennek, ugyanabból, amelyet a Claude és a ChatGPT máshol is használ.
  Ha elfogy, az ügynök kiírja, és a másik modell veszi át, amíg lehet.
- Egy közös válasz legalább hat modellhívás, egy egyszerű kettő. Naponta legfeljebb 100 hívást indít; ezt a `.env`
  fájlban a `DAILY_CALL_LIMIT` sorral módosíthatod.
- Ha a fiókodban be van kapcsolva a kereten felüli, fizetős használat, a szolgáltató azt felszámolhatja. Ha nem
  szeretnéd, kapcsold ki a Claude és a ChatGPT beállításaiban.
- Az előfizetéses mód a saját, személyes használatodra való. Ha másoknak is elérhetővé tennéd, API-kulcs kell.

**Fizetős API-kulcsokkal** is működik: másold le a `.env.example` fájlt `.env` néven, írd át a `MODE` sort `api`-ra,
és add meg a két kulcsot. Ilyenkor a `DAILY_LIMIT_USD` a becsült napi korlát; a webes keresések külön díja nincs benne.

## Biztonság és adatok

- Programot és parancsot nem futtat, és csak a `munka` mappába ír. Felülírás előtt megkérdez.
- A kéréseid és a beolvasott fájlok eljutnak az Anthropichoz és az OpenAI-hoz is.
- A Claude Code és a Codex a saját fájl- és parancseszközei nélkül, üres mappában indul.
- A beállítások (`.env`), a `data` és a `munka` mappa nem kerül fel a GitHubra.

## Fejlesztés

```bash
.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest
```

| Fájl | Feladat |
|---|---|
| `duo/team.py` | Együttműködés, tanulás, skillválogatás |
| `duo/cli.py` | A két modell előfizetéssel (Claude Code, Codex) |
| `duo/providers.py` | A két modell API-kulccsal |
| `duo/skills.py` | Skillek letöltése és telepítése |
| `duo/tools.py` | Az ügynök eszközei |
| `duo/budget.py` | Napi korlátok |
