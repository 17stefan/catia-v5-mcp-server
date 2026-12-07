# Instalare: DELMIA V5 + agenți AI (Windows)

Ghid pentru colegi: cum conectezi DELMIA V5 la agentul AI pe care îl folosești,
ca să modeleze echipamente și să facă layout-uri de celule automatizate.

Merge cu: **Claude Code, Claude Desktop, Cursor, VS Code (GitHub Copilot),
Cline, Windsurf, Gemini CLI, Google Antigravity, OpenAI Codex** (CLI, aplicație
sau extensie). ChatGPT nu poate porni programe locale (vezi la final).

## 1. Ce îți trebuie
- **DELMIA V5** (sau CATIA V5) instalat și licențiat.
- **Python 3.10+**. Verifică în PowerShell:
  ```powershell
  python --version
  ```
  Dacă dă eroare sau deschide Microsoft Store, instalează-l de pe
  https://www.python.org/downloads/ și **bifează „Add python.exe to PATH”**.
  Apoi deschide un PowerShell nou.
- Unul dintre agenții de mai sus, **instalat și pornit măcar o dată**
  (așa își creează folderul de setări, după care scriptul îl găsește).

## 2. Descarcă repo-ul
- **Cu Git:**
  ```powershell
  cd $env:USERPROFILE; git clone https://github.com/17stefan/catia-v5-mcp-server.git; cd catia-v5-mcp-server
  ```
- **Fără Git:** pe https://github.com/17stefan/catia-v5-mcp-server apeși
  **Code → Download ZIP**, dezarhivezi (de ex. în `C:\Users\<tu>\catia-v5-mcp-server`)
  și deschizi PowerShell în folderul care conține `install_delmia.ps1`.

## 3. Rulează instalarea
```powershell
powershell -ExecutionPolicy Bypass -File .\install_delmia.ps1
```
Scriptul:
1. instalează serverul MCP în Python;
2. găsește DELMIA;
3. creează folderul de lucru `Desktop\DELMIA_Automatizare`, cu instrucțiunile
   pentru agent (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`);
4. înregistrează serverul `catia-v5` în **toți agenții pe care îi găsește**.
   Fiecare fișier de setări e salvat întâi ca `<fișier>.bak`.

La final trebuie să vezi câte o linie `[ok]` pentru fiecare agent și `==> Done`.

Opțiuni utile:
| Opțiune | Ce face |
|---|---|
| `-Clients cursor,codex` | configurează doar agenții dați |
| `-Clients all` | configurează toți agenții suportați, chiar dacă nu sunt detectați |
| `-Toolset full` / `-Toolset layout` | toate uneltele (117) / doar cele pentru layout (36) |
| `-Workspace D:\Proiecte\DELMIA` | alt folder de lucru |
| `-Python C:\Python311\python.exe` | alt Python |

Numele agenților pentru `-Clients`: `claude-code`, `claude-desktop`, `cursor`,
`vscode`, `cline`, `windsurf`, `gemini`, `antigravity`, `codex`.
Ca să vezi ce agenți sunt detectați:
```powershell
python scripts\register_mcp_clients.py --list
```

**Uneltele:** agenții cu limită de unelte (Cursor, VS Code Copilot, Windsurf,
Antigravity) și Claude Desktop primesc automat setul **layout** (36 de unelte):
modelare simplă, ansambluri, layout, capturi. Restul primesc setul complet (117).

## 4. Pornește agentul și verifică
**Închide complet agentul și deschide-l din nou**, ca să încarce serverul.
Apoi verifică:

| Agent | Unde vezi că `catia-v5` e conectat | Cum îl folosești |
|---|---|---|
| **Claude Code** | `claude mcp list` sau `/mcp` în sesiune | sesiune nouă în folderul `DELMIA_Automatizare` (citește singur `CLAUDE.md`) |
| **Claude Desktop** | Settings → Developer → `catia-v5` „running” (Quit din iconița de lângă ceas, apoi redeschide) | conversație nouă; lipești la început conținutul din `AGENTS.md` |
| **Cursor** | Settings → MCP / Tools → `catia-v5` cu punct verde | deschizi folderul `DELMIA_Automatizare`, chat în modul **Agent** |
| **VS Code (Copilot)** | Command Palette → `MCP: List Servers` → `catia-v5` → Start | deschizi folderul `DELMIA_Automatizare`, Copilot Chat în modul **Agent** |
| **Cline** | iconița Cline → MCP Servers → Installed | deschizi folderul `DELMIA_Automatizare` în VS Code |
| **Windsurf** | Cascade → iconița MCP (ciocan) → Refresh | deschizi folderul `DELMIA_Automatizare` |
| **Gemini CLI** | `/mcp` în sesiune | `cd` în `DELMIA_Automatizare`, apoi `gemini` (citește singur `GEMINI.md`) |
| **Antigravity** | panoul Agent → „…” → MCP Servers → Manage → Refresh | deschizi folderul `DELMIA_Automatizare` |
| **Codex** | `codex mcp list` | `cd` în `DELMIA_Automatizare`, apoi `codex` (citește singur `AGENTS.md`) |

Meniurile pot diferi puțin de la o versiune la alta. Dacă agentul nu citește
singur instrucțiunile, scrie-i: *„Citește AGENTS.md din folderul de lucru.”*

## 5. Folosește-l
1. Deschide **DELMIA** (dacă e închis, primul apel îl pornește, în ~30 s).
2. Cere-i agentului, de exemplu:
   > Folosește MCP-ul catia-v5 și instrucțiunile din AGENTS.md. Fă layout-ul
   > unei celule cu un robot KUKA KR10, o masă de lucru de 1200×800 și un
   > conveior de intrare de 2 m.
3. Când agentul cere voie să folosească o unealtă, aprob-o.

Ce poate face: caută roboți și echipamente în bibliotecile DELMIA (KUKA, ABB,
FANUC… conveioare, paleți, garduri), modelează piese simple, plasează totul la
coordonate exacte, salvează layout-ul (`.CATProduct` + `.json`) și face capturi
de ecran (sus + izometric).

## Reguli importante
- **Nu cere analiza de coliziuni / clearance:** oprește DELMIA. Serverul nu o
  oferă.
- Nu schimba documentul activ în DELMIA cât timp agentul lucrează.
- Agenții de chat (Claude Desktop) nu pot citi capturile din `screenshots/`:
  le deschizi tu și îi spui ce e greșit.

## Probleme frecvente
| Problemă | Soluție |
|---|---|
| `python` nu e recunoscut / deschide Store | reinstalează Python cu „Add python.exe to PATH”, deschide alt PowerShell |
| „running scripts is disabled” | rulează exact comanda cu `-ExecutionPolicy Bypass` de mai sus |
| „Neither DELMIA nor CATIA V5 is registered” | DELMIA nu e instalat pe acest calculator sau nu a fost pornit niciodată |
| agentul nu apare în lista `[ok]` | pornește agentul o dată, apoi rulează din nou scriptul, sau folosește `-Clients <nume>` |
| `catia-v5` apare cu eroare în agent | deschide log-urile agentului și trimite eroarea; verifică `python -m catia_mcp --help` |
| vrei setările vechi înapoi | copiază `<fișier>.bak` peste fișierul de setări |

## Actualizare
```powershell
cd $env:USERPROFILE\catia-v5-mcp-server; git pull; powershell -ExecutionPolicy Bypass -File .\install_delmia.ps1
```
(Fără Git: descarci din nou ZIP-ul peste folderul vechi și rulezi scriptul.)
Apoi repornești agentul.

## ChatGPT
ChatGPT (aplicație sau web) nu pornește servere MCP locale. Se poate conecta
doar prin HTTP, cu un tunel public. E o configurare avansată, descrisă în
[remote-access.md](remote-access.md), și nu e recomandată pentru uz obișnuit.
