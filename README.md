# eSurvey AI Hub

Platforma AI a firmei **eSurvey GeoControl SRL** pentru topografie, cadastru, legislație și inginerie. Rulează pe
serverul BLADE, alături de Server Manager, și folosește modelele AI locale din Ollama. Datele nu ies din firmă.

| Aplicație | Rol |
|---|---|
| **Server Manager** (portul 8443) | Infrastructura: Ollama (instalare, placa video, modele), monitorizare, backup, securitate |
| **eSurvey AI Hub** (portul 8600) | Activitatea firmei: chat, documente, unelte de topografie, agenți; conturi pentru angajați |

## Ce face versiunea 0.1

- **Chat** cu modelele din Ollama, cu răspuns în timp real, raționamentul modelelor care „gândesc” într-un bloc separat,
  tabele și cod formatate, oprirea generării.
- **Conversații salvate** pe server, separat pentru fiecare utilizator. Răspunsul continuă pe server și cu pagina închisă.
- **Conturi proprii**, separate de cele ale Server Manager: parolă (minim 12 caractere), roluri *administrator* și
  *utilizator*. **2FA obligatoriu pentru administratori**, opțional pentru utilizatori (îl activează singuri din „Cont”).
- **Setări** (doar administratori): modelul implicit, memoria de lucru (contextul) și instrucțiunile pentru model.
- **Jurnal** cu autentificările și acțiunile din Hub.

## Instalare pe BLADE

Ollama trebuie să fie deja instalat și pornit din **Server Manager → eSurvey AI Hub**, cu cel puțin un model de conversație.

1. Pune codul pe server în `C:\eSurveyAIHub`, din arhivă sau direct din repository-ul privat
   [krizzatul/ESRV-AI-HUB](https://github.com/krizzatul/ESRV-AI-HUB):
   ```powershell
   git clone https://github.com/krizzatul/ESRV-AI-HUB.git C:\eSurveyAIHub
   ```
2. Deschide **PowerShell ca Administrator** în acel dosar și rulează:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
   ```
   Scriptul instalează pachetele Python (versiuni fixe, verificate după hash), îți creează **contul de administrator**
   cu cod QR pentru 2FA, face certificatul HTTPS, deschide portul 8600 **doar pentru rețeaua locală** și setează pornirea
   automată la boot (sarcina Windows `eSurveyAIHub`).
3. **Numele `hub.esurvey.ro`**: în ClouDNS adaugi o înregistrare `A`: `hub` → IP-ul local al serverului (192.168.50.101).
   E o adresă privată: din afara biroului nu duce nicăieri.
4. **Certificatul firmei**, o singură dată pe fiecare calculator din birou: din Hub, **Cont → Certificatul firmei**
   (sau direct `/ca.crt` la adresa din birou) → deschizi fișierul → *Install Certificate* → *Local Machine* → *Trusted Root Certification Authorities*.
   Apoi `https://hub.esurvey.ro:8600` se deschide fără avertisment.
5. Sau din pictograma **eSurvey AI Hub** din Server Manager → Aplicații.

Nu redirecționa portul 8600 din router: Hub-ul e gândit doar pentru birou.

## Documente

- Implicit, fișierele stau în `data\documente` (alt dosar sau disc: Server Manager → eSurvey AI Hub → Stocare), iar textul, fragmentele și drepturile în `data\documente.db` (SQLite). Nu e nevoie de alt server de baze de date.
- În Server Manager → eSurvey AI Hub → Modele trebuie descărcate **bge-m3** (căutare) și **qwen3-vl:8b-instruct** (citirea scanărilor). Varianta simplă, `qwen3-vl:8b`, raționează înainte să scrie și uneori nu mai ajunge la text.
- Un singur fir procesează documentele, în ordinea încărcării; starea se vede lângă fiecare document.

## Copia de siguranță

- **Administrare → Setări → Copie de siguranță.** Codul e în `app/backup.py`, fișierul criptat în `app/sealed.py`, conectarea la NAS în `app/winfiles.py`.
- Un fișier `aihub_AAAA-LL-ZZ_HHMMSS.hubsafe` e o copie completă. Fără parola copiilor nu poate fi deschis; ține parola și în afara serverului.
- **Pe alt disc**, dacă Hub-ul nu are drept de scriere: `icacls "E:\Copii AI Hub" /grant "*S-1-5-19:(OI)(CI)M"`, în PowerShell ca Administrator.
- **După o reinstalare:** instalezi Hub-ul cu un administrator oarecare, apoi „Restaurează din alt dosar”. Conturile devin cele din copie; adresa, portul și dosarul documentelor rămân cele noi.
- `data\backup_history.json` ține ultimele rulări (prima e cea mai nouă: `kind`, `status`, `ts`, `error`). Îl poate citi Server Manager pentru alerte.
- Datele înlocuite la restaurare rămân în `inainte_de_restaurare`, până la ștergerea din aplicație sau la următoarea restaurare.

## Fișiere atașate în chat

- Se citesc în procesul separat `app.attwork`. Stau în dosarul documentelor, la `_atasamente`, și sunt vizibile doar celui care le-a încărcat.
- **DWG:** instalează pe server [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) (verifică dacă licența lui acoperă folosirea în firmă). Hub-ul îl caută în `Program Files\ODA`. DXF nu are nevoie de el.
- Norii de puncte dau dimensiuni, niveluri, secțiuni și planul releveu în DXF (`app/releveu.py`), pentru clădiri cu pereți perpendiculari. Planul se verifică în AutoCAD peste stratul PointCloud.

## Securitate

- Acces doar din rețeaua locală: firewall `LocalSubnet` **și** verificarea adresei în aplicație, la fiecare cerere.
- Accesul din internet e oprit implicit. Pornit din Server Manager, trece prin Caddy (127.0.0.1), pe un nume separat, și cere mereu parolă și cod 2FA. Portul 8600 nu se redirecționează în router.
- Rulează sub contul **LOCAL SERVICE** (nu SYSTEM); codul e modificabil doar de Administratori.
- HTTPS cu certificat emis de CA-ul intern al firmei (restrâns la esurvey.ro și adrese private).
- Parolă scrypt + cod TOTP (obligatoriu pentru administratori), un cod nu poate fi folosit de două ori; blocare IP după 5 încercări greșite și blocare de
  cont după 10.
- Acțiunile asupra conturilor (cont nou, ștergere, 2FA nou, schimbare de rol) cer **codul 2FA al administratorului**.
- Cookie HttpOnly / Secure / SameSite=Strict, protecție CSRF, antete de securitate stricte (CSP fără scripturi externe).
- Secretele 2FA sunt criptate pe disc cu DPAPI; dosarul `data` e accesibil doar pentru serviciu, SYSTEM și Administratori.
- Hub-ul vorbește doar cu Ollama de pe același server (127.0.0.1); altă adresă e refuzată.
- Testul `tests/test_securitate.py` pică dacă apare o rută nouă fără autentificare.

## Dezvoltare

```powershell
python -m pytest -q tests      # testele folosesc un dosar de date temporar și un Ollama simulat
python -m app.main             # pornire manuală
```

## Urmează

1. Unelte de topografie apelate de model: verificare DXF, suprafețe, transformări Stereo 70 (server MCP).
2. Agenți: PV de trasare, planuri PAD din propunerea de dezmembrare, legătura cu Dosare OCPI.
