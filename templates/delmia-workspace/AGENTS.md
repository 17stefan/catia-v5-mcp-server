# DELMIA Automatizare — instrucțiuni pentru agentul AI

Fișierul e copiat ca `CLAUDE.md` (Claude Code), `AGENTS.md` (Codex, Cursor,
Copilot, Windsurf, Antigravity) și `GEMINI.md` (Gemini CLI). În aplicațiile de
chat (Claude Desktop, ChatGPT) se lipește la începutul conversației.

Aici se modelează echipamente și se fac layout-uri 3D de celule automatizate în
**DELMIA V5**, prin serverul MCP `catia-v5`
(cod: `{{SERVER_DIR}}`).

## Înainte de lucru
- DELMIA trebuie să fie deschis. Dacă nu e, primul apel MCP îl pornește singur
  (`CATIA_MCP_PROGID=DELMIA.Application`), dar durează ~30 s.
- Nu schimba documentul activ din DELMIA cât timp rulează o unealtă: uneltele
  lucrează pe documentul activ.
- `catia_diagnose` arată conexiunea și ce API-uri sunt disponibile.

## Convenții
- Unități: **mm** și **grade**. **Z în sus**, podeaua = z 0.
- Originea layout-ului (0,0,0) = punctul de referință al halei, definit în
  specificația proiectului. X = direcția principală a fluxului de material.
- Fiecare echipament modelat de noi are originea **pe podea, în centrul
  amprentei** (sau alt punct util, scris în specificație). Layout-ul plasează
  componentele după origine.
- Roboții din biblioteca DELMIA au originea la bază. `rz` = orientarea.
  Raza de acțiune e în numele modelului (ex. `KR10_R1420` → 1420 mm).
- Nume de instanțe unice și clare: `R1_KUKA`, `CONV_IN`, `MASA_1`, `GARD_N`.

## Foldere
- `specificatii/` — cerințele fiecărui proiect (`<proiect>.md`): hală, flux,
  listă de echipamente, dimensiuni, distanțe minime.
- `biblioteca/` — piesele noastre (`.CATPart`/`.CATProduct`), pe subfoldere.
- `layouts/` — layout-uri: `<proiect>.json` (sursa de adevăr) + `.CATProduct`.
- `screenshots/` — capturi pentru verificare vizuală.

## Flux de lucru
1. **Specificație** — scrie sau citește `specificatii/<proiect>.md`.
2. **Resurse** — caută întâi în bibliotecă cu `delmia_search_library`
   (roboți ABB/KUKA/FANUC/... , conveioare, paleți, rafturi, garduri, mese,
   oameni, scule; plus `biblioteca/` noastră, categoria `user`).
3. **Modelare** — ce lipsește:
   - simplu (mese, cadre, garduri, piedestale, conveioare, anvelope de mașini):
     `delmia_create_equipment_part`. Un singur apel cu primitive box/cilindru,
     culori și salvare.
   - detaliat: `catia_new_part` → `catia_create_sketch` → `catia_sketch_*` →
     `catia_pad` / `catia_pocket` / `catia_fillet` / ... → `catia_save_document`.
4. **Layout** — scrie `layouts/<proiect>.json`, apoi aplică-l cu
   `delmia_apply_layout`, într-un `catia_new_product` nou sau în layout-ul
   deschis, cu `save_path` = `layouts/<proiect>.CATProduct`. La modificări,
   schimbă JSON-ul și reaplică (componentele existente sunt doar repoziționate).
5. **Verificare** — `delmia_capture_views` (top + iso), apoi citește imaginile.
   `delmia_export_layout` dă coordonatele reale. Distanțele (culoare de acces,
   zone de siguranță, raza robotului) le calculezi din coordonate și din
   amprentele ținute în JSON.
6. Iterează până respectă specificația, apoi rezumă utilizatorului ce s-a făcut.
   Dacă nu poți citi imaginile din `screenshots/`, cere-i utilizatorului să le
   verifice și să-ți spună ce e greșit.

## Format layout JSON
Câmpurile în plus (`footprint_mm`, `note`) sunt ignorate de unealtă, dar ajută
la calculul distanțelor. Căile vin din `delmia_search_library`.
```json
{
  "proiect": "celula_paletizare",
  "items": [
    {"name": "R1_KUKA", "file": "{{STARTUP_DIR}}\\Robotlib\\V5DEVICES\\KUKA\\KR-C1\\KR10_R1420.CATProduct",
     "x": 0, "y": 1200, "z": 0, "rz": -90, "note": "raza 1420"},
    {"name": "MASA_1", "file": "{{WORKSPACE}}\\biblioteca\\echipamente\\Masa_1200x800.CATPart",
     "x": 0, "y": 0, "rz": 0, "footprint_mm": [1200, 800]}
  ]
}
```

## Reguli și limitări cunoscute
- **NU folosi analiza de coliziuni / clearance (DMU Clash)** prin API: oprește
  DELMIA V5-6R2022. Serverul nu o expune.
- `catia_measure_distance` între componente de ansamblu eșuează pe V5-6R2022.
  Distanțele se verifică din coordonate.
- `catia_move_component` e **relativă**. Pentru layout folosește poziționare
  absolută (`delmia_apply_layout` / `catia_set_component_position`).
- Căile de fișiere se dau absolute. Serverul le normalizează (`/` → `\`).
- La salvare, alertele DELMIA sunt dezactivate automat. Un fișier existent cu
  același nume e suprascris.
- Cu licența Student, fișierele salvate sunt marcate ca student.
- După modificări în codul MCP, rulează testele
  (`python -m pytest -q tests` în `{{SERVER_DIR}}`) și repornește agentul
  (sesiune nouă), ca să se reîncarce uneltele.
