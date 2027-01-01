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

Kell hozzá Python 3.11 vagy újabb és két API-kulcs. Mindkettő használat alapján fizetős, és a Claude-, illetve
ChatGPT-előfizetés nem váltja ki:

- Claude: <https://platform.claude.com>
- OpenAI: <https://platform.openai.com/api-keys>

Kattints duplán az `inditas.bat` fájlra. Első alkalommal telepít, majd megnyitja a `.env` fájlt: írd be a két kulcsot,
mentsd el, és zárd be.

Linuxon és macOS-en:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && cp .env.example .env
```

A `.env` kitöltése után:

```bash
.venv/bin/python -m duo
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
| `/allapot` | Mai költés, pontszámok, skillek, tanulságok |
| `/segitseg` | Az összes parancs |

Az ügynök a `munka` mappában olvas és ír szövegfájlokat. Ide tedd, amivel dolgoznia kell.

## Költség

A `.env` `DAILY_LIMIT_USD` sora a becsült napi korlát (alapból 5 dollár). Elérésekor az ügynök nem indít új
modellhívást, de a már futót befejezi, ezért kissé túllépheti. A becslésben a webes keresések külön díja nincs benne,
ezért a két szolgáltatónál is állíts be költési korlátot.

Egy közös válasz legalább hat modellhívás, egy egyszerű kettő.

## Biztonság és adatok

- Programot és parancsot nem futtat, és csak a `munka` mappába ír. Felülírás előtt megkérdez.
- A kéréseid és a beolvasott fájlok eljutnak az Anthropichoz és az OpenAI-hoz is.
- A kulcsok (`.env`), a `data` és a `munka` mappa nem kerül fel a GitHubra.

## Fejlesztés

```bash
.venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest
```

| Fájl | Feladat |
|---|---|
| `duo/team.py` | Együttműködés, tanulás, skillválogatás |
| `duo/providers.py` | A két modell azonos felülettel |
| `duo/skills.py` | Skillek letöltése és telepítése |
| `duo/tools.py` | Az ügynök eszközei |
| `duo/budget.py` | Költségbecslés és korlát |
