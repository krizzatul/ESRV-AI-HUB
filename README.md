# eSurvey AI Hub

Platforma AI a firmei **eSurvey GeoControl SRL** pentru topografie, cadastru, legislație și inginerie. Rulează pe
serverul BLADE, alături de Server Manager, și folosește modelele AI locale din Ollama. Datele nu ies din firmă.

| Aplicație | Rol |
|---|---|
| **Server Manager** (portul 8443) | Infrastructura: Ollama (instalare, placa video, modele), monitorizare, backup, securitate |
| **eSurvey AI Hub** (portul 8444) | Activitatea firmei: chat, documente, unelte de topografie, agenți; conturi pentru angajați |

## Ce face versiunea 0.1

- **Chat** cu modelele din Ollama, cu răspuns în timp real, raționamentul modelelor care „gândesc” într-un bloc separat,
  tabele și cod formatate, oprirea generării.
- **Conversații salvate** pe server, separat pentru fiecare utilizator.
- **Conturi proprii**, separate de cele ale Server Manager: parolă (minim 12 caractere) + cod 2FA obligatoriu, roluri
  *administrator* și *utilizator*. Administratorul creează conturile din Hub → Administrare și primește codul QR pentru
  telefonul angajatului.
- **Setări** (doar administratori): modelul implicit, memoria de lucru (contextul) și instrucțiunile pentru model.
- **Jurnal** cu autentificările și acțiunile din Hub.

## Instalare pe BLADE

Ollama trebuie să fie deja instalat și pornit din **Server Manager → AI**, cu cel puțin un model de conversație.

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
   cu cod QR pentru 2FA, face certificatul HTTPS, deschide portul 8444 **doar pentru rețeaua locală** și setează pornirea
   automată la boot (sarcina Windows `eSurveyAIHub`).
3. Deschide `https://IP-SERVER:8444` sau pictograma **eSurvey AI Hub** din Server Manager → Aplicații (de la 1.33.0).

Nu redirecționa portul 8444 din router: Hub-ul e gândit doar pentru birou.

## Securitate

- Parolă scrypt + cod TOTP, un cod nu poate fi folosit de două ori; blocare IP după 5 încercări greșite și blocare de
  cont după 10.
- Acțiunile asupra conturilor (cont nou, ștergere, 2FA nou, schimbare de rol) cer **codul 2FA al administratorului**.
- Cookie HttpOnly / Secure / SameSite=Strict, protecție CSRF, antete de securitate stricte (CSP fără scripturi externe).
- Secretele 2FA sunt criptate pe disc cu DPAPI; dosarul `data` e accesibil doar pentru SYSTEM și Administratori.
- Hub-ul vorbește doar cu Ollama de pe același server (127.0.0.1); altă adresă e refuzată.
- Testul `tests/test_securitate.py` pică dacă apare o rută nouă fără autentificare.

## Dezvoltare

```powershell
python -m pytest -q tests      # testele folosesc un dosar de date temporar și un Ollama simulat
python -m app.main             # pornire manuală
```

## Urmează

1. Mutarea colecțiilor de documente (RAG) din Server Manager, cu indexurile existente.
2. Unelte de topografie apelate de model: verificare DXF, suprafețe, transformări Stereo 70 (server MCP).
3. Agenți: PV de trasare, planuri PAD din propunerea de dezmembrare, legătura cu Dosare OCPI.
