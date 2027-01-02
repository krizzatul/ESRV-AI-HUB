# Noutăți eSurvey AI Hub

## 0.19.8 — butonul „Lucrare nouă”
- **Actualizare:** butonul „Lucrare nouă”, sus lângă titlu și jos lângă „Descarcă piesele”, golește fișierele și datele completate. Întreabă înainte de a șterge datele completate.

## 0.19.7 — meniul „Documentații cadastrale”
- **Unelte:** în locul butonului „Actualizare” e meniul „Documentații cadastrale”, cu cele 15 tipuri din Ordinul 600/2023, art. 18, inclusiv cele adăugate de Ordinul 293/2026. Deocamdată se poate face actualizarea; celelalte apar „în pregătire”.
- **Scopul din memoriu:** pentru o singură construcție scrie „edificată”, nu „edificate”.

## 0.19.6 — mai multe categorii de folosință și construcțiile deja înscrise
- **Teren cu mai multe categorii de folosință:** CP-ul are câte o parcelă pentru fiecare rând din tabelul A al PAD-ului, cu suprafața și mențiunile lui. Mențiunea scrisă o singură dată pentru toate parcelele se citește, deci memoriul are și împrejmuirea. Categoria de folosință nu mai apare ca schimbată când e aceeași.
- **Suprafață diferită de cea intabulată, la mai multe categorii:** Hub-ul verifică să fi rămas neschimbată suprafața de curți construcții, iar diferența să fie la celelalte.
- **Construcțiile din cartea funciară:** Hub-ul propune „rămâne” când planul are același număr, aceeași suprafață și aceeași situație a actelor, respectiv „se radiază” când planul nu le mai are. Propunerea se poate schimba în pagină.
- **Construcția care rămâne neschimbată** își ia suprafața din acte din extras. Fără certificat fiscal, valoarea ei de impozitare în CP e 0.
- **Radierea unei construcții cu acte** atenționează când lipsesc autorizația de desființare sau procesul-verbal de recepție. Cea fără acte se radiază fără ele.
- **Vecinii scriși cu „propr.”** în plan ajung în memoriu.
- **Declarația notarială** privind suprafața se compară cu PAD-ul.
- **Diacritice în piese:** strada și prenumele vecinilor se scriu cu diacritice, chiar dacă PAD-ul sau extrasul nu le au. Numele de familie nu se ghicesc.
- **Stațiile folosite doar la orientare** intră în tabelul punctelor determinate GPS.
- Chenarul cartușului nu mai apare printre contururi, iar străzile se scriu în CP fără diacritice.
- **Scopul din memoriu** cuprinde „introducere grafică în aplicația eTerra” când imobilul nu are grafică acolo.
- **CP-ul** se face în Hub, deci nu mai e cerut printre fișierele de intrare și lipsa lui nu mai apare la verificare.

## 0.19.5 — localitățile cu diacritice
- **Localitățile din județul Constanța** se scriu cu diacritice în memoriu și în celelalte piese: la adresă, la vecini și la emitentul actelor. Extrasele și nomenclatorul ANCPI le dau fără. În CP și în numele fișierelor, adresa rămâne fără diacritice.
- **Memoriul unui imobil fără grafică în eTerra** spune pe ce bază a fost întocmit planul de situație vizat de primărie.

## 0.19.4 — imobil fără grafică în eTerra
- **Extras fără detalii liniare:** Hub-ul știe că imobilul nu are grafică în eTerra. Când nici limitele nu sunt materializate, cere la dosar nota de respingere și planul de situație vizat spre neschimbare, iar memoriul descrie de unde vin limitele.
- **Nota de respingere** și **planul vizat** („Plan Vizat - ZZLLAAAA.pdf”) se recunosc. În CP, planul are la număr „Plan vizat”. Coordonatele lui se compară cu PAD-ul.
- **Inventarul punctelor măsurate** are doar punctele desenate în PAD, pe stratul „Masuratori”, și stațiile folosite. Punctele din altă lucrare, aflate în același carnet, nu mai intră.
- **Suprafața din acte** e cea scrisă în PAD; dacă extrasul are alta, apare o atenționare.
- Coordonatele colțurilor nu se mai rotunjesc de două ori, ceea ce putea da o diferență de un milimetru față de plan.

## 0.19.3 — titlul de lângă ștampilă și blocul cu literă
- **Actele cu ștampila de înregistrare lângă titlu** se recunosc și când modelul le citește pe același rând, ca la procesele-verbale de recepție.
- **Blocul din buletin** se compară cu aceeași adresă din autorizație și din certificatul fiscal: „I7” citit „17” e semnalat.
- **Memoriul tehnic:** distanța dintre cele două tabele cu puncte de stație e mai mică.

## 0.19.2 — actele comparate între ele
- **Proprietarul scris în mai multe feluri** în extras, cu și fără cratimă, e o singură persoană, deci buletinul i se potrivește. În piese și în CP, numele se scrie fără cratimă.
- **Data măsurătorilor** e cea din numele fișierului. Ceasul aparatului, care se resetează fără baterie, apare doar ca informare.
- **Suprafața din acte a construcțiilor** se ia din certificatul de edificare. Suprafețele din certificat, din adeverință și din certificatul fiscal se compară cu planul.
- **Autorizația și procesul-verbal** citate în alte acte se compară între ele: aceeași autorizație cu două date e semnalată. Ele nu sunt obligatorii în dosar.
- **Expertiza tehnică** se recunoaște și e cerută, împreună cu certificatul de edificare, când construcția a fost atestată în baza ei.
- **Colțul nemăsurat** al unei clădiri dreptunghiulare, care se potrivește cu celelalte trei, e doar o informare.
- Două anexe din același an își primesc fiecare valoarea de impozitare, după suprafață.
- La extras nu mai apare „cotele însumează 2, nu 1/1” după o alipire a acelorași proprietari.

## 0.19.1 — adresa din toate cele trei feluri de buletine
- **Cardul electronic**, cu adresa pe fișa din RO CEI Reader: decuparea imaginii nu mai taie rândurile lungi. Înainte, din „Domiciliu” rămânea doar începutul.
- **Cardul nou cu adresa pe verso:** se citesc CNP-ul și numărul documentului, iar rândurile optice de pe spate se verifică și când nu conțin CNP-ul.
- **Buletinul vechi**, cu adresa pe față, se citește ca înainte.
- Umbra de la marginea foii nu mai micșorează buletinul în imaginea dată modelului.

## 0.19.0 — mai multe carnete de stație totală
- **Toate carnetele stației totale** intră în memoriu, în inventar și în „Carnet TS”, în ordinea în care s-a măsurat. Înainte se folosea doar primul.
- **Numerele punctelor sunt cele din PAD**, când punctele sunt desenate acolo. O stație cu un nume deja folosit devine S1-2. Carnetele rămân ca în teren.
- **Carnetul GPS fără nicio legătură cu PAD-ul** nu mai intră în dosar, iar Hub-ul îți spune. Tot el te atenționează când stațiile nu au carnet GPS.
- **Data GPS** nu mai e înlocuită cu cea a stației totale când numele lucrării o confirmă.
- **Suprafața:** „modificarea suprafeței imobilului” apare doar dacă se schimbă suprafața măsurată din cartea funciară.
- **Împrejmuirea** se ia din mențiunile PAD-ului: „împrejmuit pe toate laturile” sau „împrejmuit parțial”.
- **Actele:** emitentul se recunoaște și din antetul „COMUNA …”, auditorul din certificatul energetic, iar valorile de impozitare ajung singure la clădirea lor, după anul construirii sau suprafață.
- **Atenționări noi:** certificate fiscale ieșite din termen și date scrise imposibil în acte.
- **Buletinele noi** se citesc și din rândurile optice de pe spate, cu cifrele de control verificate.

## 0.18.5 — citirea fișierelor, la rând
- **Fișierele și paginile scanate** de la documentații și extrase se citesc câteva deodată, iar restul așteaptă la rând, ca Hub-ul să răspundă repede și când lucrează mai mulți. Numărul se schimbă din `config.json`: `read_parallel` (4) și `scan_parallel` (2).
- Numele fișierelor încărcate nu mai apar în adresa cererii.
- Îmbunătățiri mici de siguranță la primirea cererilor.

## 0.18.4 — punctele măsurate în DXF-ul pentru OCPI
- **Stratul „Statii si elemente noi”** ia punctele din PAD, de pe stratul „Masuratori”. Dacă punctele măsurate nu sunt desenate acolo, toate sau doar o parte, Hub-ul te întreabă la verificare dacă le ia din carnetele de teren. Înainte, stratul ieșea gol fără niciun mesaj.
- **Punctele luate din carnete** au numărul, cota și codul din inventarul de coordonate și sunt desenate la fel ca în PAD. Cele deja desenate nu se dublează.
- Dacă ceri piesele înainte să răspunzi, Hub-ul te duce la întrebare, iar arhiva pornește singură după răspuns.
- **Testele automate** de pe GitHub rulează o singură dată la fiecare versiune, doar pe Windows, ca să nu se termine minutele gratuite.

## 0.18.3 — tabelele la capăt de pagină
- **Tabelele** trec pe două pagini doar dacă fiecare pagină are cel puțin un rând de date. Titlul și capul de tabel nu mai rămân singure la sfârșitul paginii, în memoriu și în celelalte piese.
- **Memoriul tehnic:** rândul „ANEXA NR. 15” din colțul din dreapta sus e scris mai mic, cu 9 puncte, la fel ca în cerere și în declarație.
- **Tipul lucrării**, la punctul 2 din memoriu, e „Documentație de actualizare informații cadastrale” la toate lucrările. Ce anume se actualizează e descris la punctul 4.

## 0.18.2 — ce rămâne scris din altă lucrare
- **Memoriul din „Cereri si Anexe Lucrare.pdf”** se compară cu lucrarea: adresa, numărul cadastral, suprafața, proprietarii, actele cu datele lor, lucrările GPS și TS și zilele de măsurători. Ce a rămas din altă lucrare apare cu roșu, înainte de depunere.
- **Numărul cadastral se verifică în fiecare act separat.** Dacă un act are numărul greșit, iar altul îl îndreaptă, Hub-ul spune care acte au rămas cu greșeala.
- **Extrase din format vechi, cu adresa incompletă:** adresa se ia din PAD, iar Hub-ul te atenționează. Notarea adresei intră în scop doar dacă ai adeverința cu nomenclator stradal.
- **Vecinii scriși cu nume** („vecin: …”) se recunosc în plan.

## 0.18.1 — ștampila pe inventare
- **Inventarele de coordonate și calculul analitic** au ștampila cu semnătura pe fiecare pagină, în chenar, deasupra rândului „Sistem de proiecție utilizat”. Varianta provizorie rămâne fără ea. Tabelul punctelor măsurate e puțin mai îngust, ca ștampila să nu acopere codurile.

## 0.18.0 — ștampila și semnătura
- **Ștampila cu semnătura** apare pe fiecare pagină din memoriul tehnic și din carnetele GPS și TS, în colțul din dreapta jos, în spatele textului. Imaginea se încarcă o singură dată, din Setări → Ștampilă.
- **Imaginea stă doar pe server**, în folderul de date, și intră în copia de siguranță. O poate încărca, vedea și scoate doar un administrator.
- **Când nu se pune:** pe memoriul provizoriu, pe piesele descărcate dintr-un cont obișnuit și când în formular e trecută autorizația altcuiva. Hub-ul spune de fiecare dată de ce lipsește.
- **Ultima pagină din memoriu:** data și executantul stau jos, lângă ștampilă, cu „Ing.” în fața numelui și autorizația în cursive. Ultimul rând din listă rămâne pe aceeași pagină cu ele.
- **Toate documentele Word au același font**, Times New Roman: cererea, declarația, memoriul, inventarele, carnetele și raportul.

## 0.17.1 — încheierea OCPI și buletinele noi
- **Încheierea OCPI:** se citește din folderul OCPI și se compară cu lucrarea: actele cu datele lor, proprietarii și numărul cadastral. O dată scrisă greșit de OCPI apare cu roșu; actele depuse la completare, doar ca informare.
- **Buletinele cu 7 cifre:** Generare CP primește doar 6, deci în CP rămân primele 6, fără să mai apară ca greșeală. Cererea și declarația au numărul întreg.
- **Datele din buletin:** când seria sau numărul diferă, mesajul le arată pe amândouă. Hub-ul te anunță și când în Documente nu e buletinul proprietarului.
- **Adresa unei parcele se scrie ca în PAD**, chiar dacă extrasul vechi are și sola sau tarlaua.
- **Suprafața terenului din CP:** diferența de 1 mp care vine doar din rotunjirea coordonatelor e o informare, nu o greșeală.

## 0.17.0 — carnete GPS și schimbarea destinației
- **Mai multe carnete GPS într-o lucrare:** se citesc toate și apar toate în memoriu, cu toate zilele în care s-a măsurat, iar carnetul Word le cuprinde pe toate. Până acum, din folder rămânea doar ultimul.
- **Numerotare continuă:** când două carnete folosesc aceleași numere pentru puncte diferite, inventarul continuă numerotarea, în ordinea în care s-a măsurat. În carnete rămân numerele din teren, iar stațiile (S1, S2) nu se schimbă.
- **Extravilan → intravilan:** Hub-ul vede schimbarea destinației și o trece în scop, în tipul lucrării și în cerere. Fără CP pornește de la ce scrie în extras și te avertizează dacă un act spune că terenul a trecut în intravilan. După recepție verifică dacă schimbarea a fost înscrisă.
- **Actele:** se recunosc „H.C.L.” și „Adeverință”, cu primăria ca emitent.
- **Memoriul:** stația totală și distomatul nefolosite rămân în listă, cu textul barat. În tabelele de stații intră doar stațiile folosite de stația totală; când nu sunt, rămâne un rând gol.
- **Limite nematerializate:** memoriul spune că au fost verificate, nu măsurate. Împrejmuirea se ia din mențiunile parcelei din PAD.
- **Verificări noi:** suprafața scrisă greșit în tabelul din PAD.dwg și numerele cadastrale din plan care diferă printr-o cifră de cele din acte.
- **Vecinii:** se recunosc și drumurile de exploatare, canalele și parcelele („DE 99/4”, „HC 7”, „A 99/3”).
- **Imobil fără stradă:** CP-ul are parcela la descriere și la numărul parcelei, cererea o are în coloana ei, iar adresa se scrie ca în PAD.

## 0.16.4 — clădiri fără acte
- **La o clădire fără acte nu se trece valoarea de impozitare:** câmpul e închis, CP-ul nu o conține, iar verificarea nu mai spune că lipsește.
- **Certificatul fiscal (issue #38):** o sumă se ia întreagă sau deloc. „12 345,67” se citește corect, iar una care se poate citi în două feluri se lasă pe seama ta.
- **Totalul nu mai e luat drept valoarea unei clădiri**, oricum ar fi scris, și se verifică și când e într-o imagine.
- **Două clădiri cu aceeași valoare** se numără ca două când totalul o arată, iar valoarea nu se mai propune singură.
- **O sumă dintr-un tabel de clădiri** se semnalează și când e sub 100 sau seamănă cu un număr de act.

## 0.16.3 — titluri scrise greșit de model
- **Actul se recunoaște și când modelul greșește o literă în titlu**, de exemplu „LOCUIȚEI” în loc de „LOCUINȚEI”. Valabil pentru toate felurile de acte și pentru valoarea din certificatul fiscal.
- Numele, numerele și emitenții nu se îndreaptă niciodată singure.
- **Certificatul fiscal (issue #36):** se citesc și tabelele mici lipite ca imagine, iar sumele fără zecimale sau scrise sub altă denumire se iau ori se semnalează, nu se pierd.
- **Totalul din certificat e folosit drept control:** dacă valorile clădirilor nu dau totalul, valoarea de impozitare rămâne goală și pagina spune de ce.

## 0.16.2 — citirea scanărilor
- **Actele și buletinele scanate rămâneau uneori necitite**, deși erau lizibile: modelul `qwen3-vl:8b` raționează înainte să scrie și uneori nu mai ajunge la text. Hub-ul folosește acum **`qwen3-vl:8b-instruct`**, care scrie direct textul, imediat ce îl descarci din Server Manager. Până atunci rămâne pe cel vechi și, când nu primește text, mai încearcă o dată fără raționament.
- **„Necitit” nu mai arată ca „neclar”:** pagina spune ce acte și buletine nu s-au citit și de ce, iar butonul „Citește din nou ce nu s-a citit” le reia doar pe acelea. Un act necitit nu le mai oprește pe celelalte.
- **„Citit parțial”:** când o pagină lipsește sau modelul s-a oprit la jumătatea ei, actul nu mai apare ca citit, iar butonul reia doar paginile lipsă. Fără prima pagină, felul actului nu se ghicește din celelalte.
- **Coada nu se mai oprește la un act cu probleme.** Dacă modelul nu răspunde deloc, actele rămase apar „în așteptare”.
- **Un act reluat se completează** și după ce ai editat lista de mână; ce ai scris tu rămâne.
- **Certificatul fiscal** se citește în întregime, cu paginile din mijloc, cu cele scanate dintr-un PDF cu text și cu tabelele lipite ca imagine peste text. Dacă o pagină rămâne necitită sau actul e prea lung, valoarea de impozitare nu se completează singură.
- **Emitentul poliței e brokerul, niciodată PAID.** Când apar doi intermediari sau niciunul, îl completezi tu. O adresă despre poliță nu mai trece drept poliță.
- **Polița de asigurare** se recunoaște și când titlul ei iese lipit de codul de bare sau într-o celulă de tabel. Dacă modelul se blochează repetând același lucru, pagina se citește încă o dată.
- La actele fără fel sau emitent poți deschide **„Ce a citit modelul”**, ca să vezi de ce.
- **Numele proprietarilor** își păstrează diacriticele din extrasul CF când buletinul e citit fără ele.

## 0.16.1 — reparații după auditul independent
- **Lucrările nu se mai amestecă** (AUD-001): un răspuns întârziat al unei lucrări închise nu mai schimbă nimic în cea deschisă. Fiecare persoană are identificatorul ei, deci ștergerea sau reordonarea nu mută datele la altcineva.
- **Ce ai scris sau ai șters de mână rămâne** (AUD-002): citirea buletinelor și a actelor completează doar câmpurile neatinse. Diferențele se afișează, iar când nu e sigur al cui e un buletin, alegi tu.
- **Punctele GPS și ale stației totale** (AUD-003): pragul de 50 mm dă același rezultat oriunde în Stereo 70, iar un punct redenumit nu mai poate înlocui altul (GPS1, apoi GPS1_2). Același număr la două poziții din același carnet păstrează ambele puncte.
- **„Fără acte”** (AUD-004) se recunoaște și cu diacritice. PAD-ul are întâietate față de CP-ul deja făcut, iar contradicția apare la verificare.
- **CP-ul și DXF-urile cu probleme grave nu mai ies ca piese finale** (AUD-005): suprapuneri, contururi care ies din teren, numere repetate, situație juridică contradictorie. În arhivă intră doar variante marcate PROVIZORIU, în folder separat, iar pagina și raportul spun de ce.
- Imobilul cu **mai multe parcele** (AUD-006) oprește CP-ul final, până când CP-ul va putea cuprinde toate parcelele.
- **Contururile de pe straturile Imobil și Cladiri nu se mai pierd** (AUD-007): construcțiile sub 0,5 mp se citesc, iar cele care nu pot fi citite apar cu motivul și poziția lor și opresc piesele finale.
- **Listele nu se mai taie** (AUD-009): până la 100 de proprietari, acte și construcții. Peste limită apare un mesaj și nu se face nicio piesă.
- **Puncte pierdute încă de la citirea carnetului:** același nume dat la două poziții aflate la peste 5 cm păstrează ambele puncte, și în carnetul stației totale, și în GPS, și în fișierele cu puncte. Peste 5000 de puncte apare un mesaj, nu o listă tăiată.
- **Orice problemă gravă oprește piesele**, dacă nu e trecută anume ca informativă (de exemplu diferențele față de un CP vechi). Oprește și construcția din cartea funciară la care nu ai ales ce se întâmplă, și PAD-ul care diferă de planul DXF.
- **Memoriul, inventarele, cererea și declarația** ies și ele ca PROVIZORIU când planul are probleme grave, fiindcă folosesc aceleași suprafețe și coordonate. Când e oprit doar CP-ul, rămân finale.
- **Buletinul altei persoane** oprește CP-ul. Un prenume în plus sau numele inversat doar se semnalează.
- **CP-ul altui imobil**, rămas în folder, nu mai schimbă nimic: nici datele propuse, nici categoria, scopul, cererea sau CP-ul nou.
- **Stațiile din GPS care nu apar în carnetul stației totale** nu au fost folosite: nu intră în inventar și nu mai apar nici la punctele GPS fără soluție fixă.
- **PAD-ul e sursa pieselor** când în folder sunt și DXF-uri. Planurile se compară în ambele sensuri: o clădire care e doar într-unul oprește piesele.
- **Schimbarea categoriei de folosință** se ia din ce alegi în pagină.
- **În PAD** se văd și arcele din poliliniile vechi, contururile desenate de două ori și clădirile din afara terenului. O clădire desenată și pe alt strat nu se mai pierde.
- Un **nor de puncte text** (PLY, PTS) cu mai puține puncte decât scrie în el e refuzat.
- Un **nor de puncte citit doar parțial** e refuzat, cu numărul de puncte citite.
- Dacă Windows **nu poate cripta o parolă**, modificarea nu se salvează și apare un mesaj; pe disc nu mai ajunge parola necriptată.
- Pagina „Actualizare” are teste într-un browser adevărat, rulate la fiecare modificare.

## 0.16.0 — datele proprietarilor, citite din buletine
- În Actualizare, Hub-ul citește copiile de buletin din folderul **Documente**, numite `CI Nume Proprietar.pdf`, și completează numele, prenumele, CNP-ul, seria, numărul și domiciliul. Merge și cu PDF-ul făcut de RO CEI Reader.
- CNP-ul, seria și numărul se verifică cu cifrele de control din rândurile de jos ale buletinului. Ce nu iese limpede rămâne gol.
- Buletinul se leagă de proprietarul din extras după nume. Dacă nu se potrivește cu niciunul, îl poți adăuga cu un buton.
- Verificarea semnalează când datele din formular sau din CP nu sunt cele din buletin. Pagina arată și dacă buletinul a expirat.
- Citirea se face pe server, cu modelul local. Imaginile și datele nu se păstrează.

## 0.15.0 — actele din Dosar se citesc singure
- În Actualizare, Hub-ul deschide pe rând actele din Dosar (`număr-ZZLLAAAA.pdf`) și completează **felul actului și emitentul** în „Situația juridică”, deci și în memoriu și în CP.
- Actele scanate se citesc cu modelul de imagini de pe server, cât timp completezi restul formularului. Pagina arată la ce act s-a ajuns.
- Se completează doar ce scrie limpede. Când felul sau emitentul nu reies, câmpul rămâne gol și îl treci de mână. Ce ai completat deja nu se schimbă.
- Valoarea de impozitare se propune din certificatul fiscal, când lucrarea are o singură construcție cu acte.
- Actele și textul lor nu se păstrează pe server.

## 0.14.0 — CP-ul și DXF-urile făcute de Hub
- În Actualizare, Hub-ul face **DXF-ul pentru OCPI** și **DXF-ul pentru eTerra** direct din `PAD.dwg`. DXF-ul pentru OCPI ia punctele măsurate și textele planului, fără cartuș, tabele, cote, hașuri și caroiaj. Are nevoie de ODA File Converter pe server.
- Hub-ul face și **CP-ul (.cpxml)**, în formatul programului Generare CP 2.78. Terenul și construcțiile vin din plan, destinațiile și mențiunile din PAD, iar numerele și datele actelor din numele fișierelor din Dosar.
- De completat rămân: numărul CP-ului, datele proprietarilor din actele de identitate, felul și emitentul actelor și valoarea de impozitare. CNP-ul se verifică după cifra de control. Cât timp lipsește ceva obligatoriu, CP-ul nu se scrie, iar verificarea spune ce lipsește.
- **Localitatea** se alege dintr-o listă cu toate localitățile din țară, iar codurile SIRUTA se pun singure. Lista, felurile de artere și felurile de acte sunt cele din kitul Generare CP 2.78.14.
- La un CP deja făcut, Hub-ul compară localitatea și felul arterei cu adresa imobilului, inclusiv la fiecare construcție.
- Verificarea spune dinainte ce ar semnala „Validare” din Generare CP: valoarea de impozitare lipsă, construcții în extravilan, diferența de suprafață peste 2% și 5%.
- Datele persoanelor nu se păstrează în Hub.
- Tabelele A și B, adresa și scara se citesc direct din planșa „PAD OCPI” a desenului. **Mențiunile construcțiilor se copiază întocmai** din tabelul B, iar „Fără acte” de acolo debifează „Cu acte”.
- **Valoarea de impozitare** se scrie ca în certificatul fiscal și se rotunjește în sus. Suprafața din acte a construcției are câmp separat.
- **Punctele GPS și ale stației totale**: la cel mult 5 cm în plan rămâne punctul stației, orice nume ar avea cel din GPS. Același nume la altă poziție devine GPS1, GPS2 și așa mai departe.
- La clădirile mici, cu numărul scris lângă contur, numărul se dă celei mai apropiate, cu atenționare.
- Layerele din DXF-uri au culorile și grosimile din șablonul eSurvey.
- CP-ul se deschide și se validează în Generare CP înainte de depunere.

## 0.13.3 — construcții pe stratul greșit
- În Actualizare, verificarea te atenționează când o construcție e desenată pe alt strat decât „Cladiri”, de exemplu pe „Imobil”. Se verifică `PAD.dwg` și ambele DXF-uri.
- O construcție numerotată, rămasă pe „Imobil”, e propusă totuși ca o construcție, ca să nu lipsească din piese.
- Titlul tabelului de coordonate din PAD nu mai e luat drept vecinătate.

## 0.13.2 — aparatura în memoriu
- GPS-ul, stația totală și distomatul sunt completate din start, cu serie și precizie. GPS-ul se trece în memoriu dacă lucrarea are folderul `Masuratori/GPS`, stația totală dacă are `Masuratori/TS`, iar distomatul dacă se atașează relevee.
- Sistemul de poziționare este ROMPOS, iar corecțiile se citesc din fișierul .rw5 (rândul „RTK Method … Network”).
- Dacă GPS-ul din carnet are altă serie decât cea din memoriu, apare la verificare.

## 0.13.1 — actualizări cu acte, adresă și categorie de folosință
- La construcțiile **cu acte**, scopul lucrării devine „înscrierea corpului de construcție”, iar mențiunile din PAD (anul edificării, certificatul energetic) ajung în memoriu.
- Construcțiile **fără acte** nu mai cer bifele „înscriere construcții” și „extindere / radiere construcții”: sunt doar figurate pe PAD și introduse grafic în eTerra. După avizare se verifică dacă cele vechi apar barate în extras.
- **Textul barat din extrasele de carte funciară** se recunoaște: construcțiile și înscrierile radiate sunt marcate ca atare în chat, în Unelte → Extrase CF, în Excel și în Actualizare. Până acum erau citite ca active.
- În extrase, cotele de proprietate se adună separat pentru teren și pentru fiecare construcție, deci nu mai apare greșit „însumează 2, nu 1/1”.
- Când adresa din CP nu e cea din extras, Hub-ul o propune pe cea nouă și adaugă **notarea adresei**. La fel cu **schimbarea categoriei de folosință**. Amândouă apar și la ce ai de bifat în cerere, iar după avizare se verifică dacă au ajuns în cartea funciară.
- **Actele** din CP se compară cu fișierele din Dosar, după număr și dată. Felul fiecărui act se alege din listă, pentru că CP-ul nu îl spune.
- Împrejmuirea se ia din CP, iar vecinătățile de tip „Lot 1, Cvartal 3” se citesc din plan.
- Executantul și autorizația sunt completate din start, aceleași la toate lucrările.
- **Cererea și declarația** se fac doar dacă bifezi opțiunea lor.
- Stațiile din fișierul GPS care nu apar în carnetul stației totale (ale altei lucrări) nu mai intră în inventar.
- Opțiune nouă: interioarele măsurate cu distomatul, fără relevee atașate. Tipul lucrării se poate schimba.
- Mai puține alarme: numerotarea diferită din CP e doar informativă, la fel colțurile de construcție aflate la mai puțin de 10 cm de punctul măsurat.

## 0.13.0 — documentația de actualizare
- În **Unelte** există tabul **Actualizare**. Alegi folderul lucrării (sau arhiva lui ZIP ori RAR), iar Hub-ul ia singur din CP, Dosar, Masuratori, OCPI și Planuri ce îi trebuie și completează ce găsește: proprietarii, suprafețele, construcțiile, vecinătățile scrise în plan și ordinea stațiilor.
- **Verificarea** compară fișierele între ele: planul cu CP-ul, construcțiile cu punctele măsurate, vizele recalculate, datele măsurătorilor, seria GPS-ului, construcțiile vechi care trebuie radiate. Cu extrasul din OCPI, vezi și ce nu a ajuns în cartea funciară.
- Compară și cele trei planuri (PAD.dwg, DXF-ul pentru OCPI, DXF-ul pentru eTerra), verifică dacă fișierele atașate în „CP, DXF, Masuratori.pdf” sunt cele din foldere și dacă PAD.pdf sau CP-ul au rămas în urmă. Pentru PAD.dwg e nevoie de ODA File Converter pe server.
- Verifică și PDF-urile din Dosar: „PAD.pdf” să aibă aceleași suprafețe, construcții și destinații ca planul și CP-ul, iar „Cereri si Anexe Lucrare.pdf” să aibă toate piesele, în ordine.
- **Descarcă piesele** face cererea (Anexa 13), declarația (Anexa 14), memoriul tehnic, inventarele, calculul analitic și carnetele în Word, plus un raport de verificare intern. Cererea și declarația se completează cu datele proprietarului din CP. Ce lipsește apare cu roșu în memoriu, ca loc de completat.
- Cifrele le calculează programul, nu modelul AI. Fișierele lucrării nu se păstrează pe server.
- Nu face încă: PAD-ul, CP-ul și PDF-urile finale. Ștampila și semnătura le pui tu.
- **Fără limită la numărul de fișiere** atașate în conversație, din arhivă sau alese direct. În fereastra arhivei ai „Bifează tot”, „Fără poze” și „Debifează tot”.
- Când fișierele nu încap toate în ce poate citi modelul odată, Hub-ul caută în toate și îi dă părțile potrivite cu întrebarea, plus lista tuturor fișierelor. Un fișier numit în întrebare are prioritate.
- Citirea pozelor și a scanărilor se oprește după 5 minute la o întrebare și continuă la următoarea; ce s-a citit se păstrează.

## 0.12.0 — arhive, CP și măsurători în chat
- În meniul „+” există **Arhivă**; ZIP și RAR se pot și trage peste conversație. Hub-ul le desface pe server și îți arată cuprinsul pe dosare.
- Dacă arhiva are mai multe fișiere decât încap într-o conversație (10), alegi ce se citește. Documentele și planurile sunt bifate din start; pozele și a doua variantă a aceluiași fișier (de ex. dosarul „Semnate”), nu.
- Se citesc și **CP-ul (.cpxml), carnetul GPS (.rw5) și punctele .crd**, din „+” → „CP și măsurători” sau din arhivă. Programul scoate datele ordonat, calculează suprafețele din coordonate și arată nepotrivirile (de ex. suprafața scrisă față de cea din contur, puncte fără soluție fixă).
- Arhiva nu se păstrează, iar fișierele nealese se șterg imediat. Limite: 2 GB arhiva, 5 GB desfăcută. Arhivele cu parolă nu se pot citi.

## 0.11.6 — culorile autentificării
- Pagina de autentificare are fundalul și cardul albastru-închis, cu butonul și câmpul activ albastre, ca în celelalte aplicații ale firmei.

## 0.11.5 — câmpul „Cod 2FA”
- La autentificare, câmpul „Cod 2FA” arată la fel ca „Utilizator” și „Parolă”.

## 0.11.4 — pagină de autentificare nouă
- Autentificarea are aspectul comun al aplicațiilor firmei: pictograma, numele, câmpurile și un buton care arată parola.
- Regulile rămân cele de până acum. Din internet, utilizatorul, parola și codul 2FA se cer împreună, pe aceeași pagină, deci nimeni nu află dacă a ghicit parola.
- Certificatul firmei se descarcă acum de la **Cont**, când ești în birou.

## 0.11.3 — pictogramă nouă
- Pictograma Hub-ului e acum un creier electronic, în stilul comun al aplicațiilor firmei: în browser, pe telefon și în interiorul Hub-ului. La autentificare rămâne logo-ul firmei.
- Instalat ca aplicație din Chrome, Hub-ul apare pe desktop cu numele „eSurvey AI Hub” și cu pictograma lui.
- Mesajele care trimit la Server Manager folosesc noul nume al aplicației din panou: „Server Manager → eSurvey AI Hub” în loc de „Server Manager → AI”.

## 0.11.2 — adresa din internet fără port
- La **Cont**, adresa publică apare fără `:443` când Server Manager (de la 1.55.0) publică Hub-ul pe portul standard: `https://ai.esurvey.ro`. Cu alt port, adresa rămâne ca înainte.

## 0.11.1 — diacritice în instrucțiuni și alegerea dosarului
- Reparat: actualizarea strica diacriticele din instrucțiunile pentru model („EÈ™ti” în loc de „Ești”). Scriptul de instalare nu le mai atinge, iar textul deja stricat se reface singur la pornire, cu tot ce ai scris tu în el.
- **Răsfoiește** la dosarul copiilor: discurile și dosarele serverului, partajările de pe NAS și „Dosar nou”. Merge și la „Restaurează din alt dosar”.

## 0.11.0 — copie de siguranță proprie
- **Administrare → Setări → Copie de siguranță** (doar administratori): copie zilnică la ora aleasă, „Fă o copie acum” și numărul de copii păstrate. Intră conturile, conversațiile cu fișierele lor, documentele, șabloanele, setările și certificatul firmei, fără limita de 1 GB pentru documente din copia panoului.
- **Destinația:** alt disc sau NAS. Hub-ul rulează ca LOCAL SERVICE, care în rețea nu are cont, deci pentru NAS se scriu un utilizator și o parolă de acolo. La salvare se scrie și se recitește un fișier de probă; dacă nu se poate, mesajul spune ce e de făcut.
- **Criptare** cu parola aleasă (AES-256). Codurile 2FA sunt decriptate la copiere și criptate din nou la restaurare, deci copia merge și după reinstalarea Windows-ului.
- **Verificare:** fiecare copie e recitită și comparată fișier cu fișier înainte să fie considerată bună. Un eșec apare administratorilor sus în pagină și în istoric, iar copiile vechi nu se șterg. O oră ratată cu serverul oprit se recuperează la pornire.
- **Restaurare** din aplicație, și pe o instalare nouă („Restaurează din alt dosar”). Dacă ceva nu reușește sau serverul se oprește la mijloc, rămân datele dinainte. După o restaurare reușită, ele se păstrează alături până le ștergi. Certificatul firmei e cel din copie, deci pe calculatoare nu se reinstalează nimic.
- Norii de puncte în curs de citire nu intră în copie; originalele lor nu se păstrează nici acum pe server.

## 0.10.1 — releveu mai stabil
- Un dulap sau un raft până aproape de tavan nu mai taie colțul încăperii.
- Încăperile se stabilesc doar după pereții văzuți sub tavan, așa că planul nu mai depinde de orientarea sau de densitatea norului.

## 0.10.0 — releveul caselor mobilate
- Încăperile se citesc de sub tavan, unde mobila, draperiile și ușile deschise nu ascund pereții. Pereții despărțitori de 10–12 cm sunt găsiți corect.
- Ușile și ferestrele se citesc din grosimea peretelui, după glafuri și buiandrug, deci și când au draperii în față. Ce e ascuns de un dulap nu mai e luat drept gol.
- Grosimea pereților exteriori se ia din fața văzută de afară, când există; altfel e presupusă după ceilalți pereți.
- Pardoseala acoperită de lucruri se caută în încăperi, nu de unde încep pereții din afară.
- Grinzile de sub tavan nu mai împart încăperea, iar streășina scanată din afară e ignorată.
- Ușile mai late de 1,25 m se desenează cu două foi egale, de verificat.

## 0.9.0 — răspunsul continuă pe server
- Răspunsul se scrie și se salvează pe server chiar dacă închizi pagina, se blochează telefonul sau pică netul. La revenire se deschide conversația cu răspunsul așteptat.
- Dacă legătura se întrerupe, pagina se reconectează singură și continuă de unde a rămas.
- O întrebare pusă de pe telefon se vede și pe calculator, cu răspunsul în curs. Răspunsurile terminate cât nu te uitai au semn verde în listă.
- „Oprește” oprește imediat și modelul, chiar dacă încă se încarcă în placa video.
- Dacă trimiterea nu reușește, întrebarea și fișierele revin în casetă. Un răspuns oprit sau pierdut la repornirea Hub-ului se poate cere din nou cu un buton.
- Limite: cel mult 5 răspunsuri în lucru de persoană și o oră pentru un răspuns.

## 0.8.0 — extrase de carte funciară
- **Unelte → Extrase CF:** tragi unul sau mai multe extrase PDF și primești imobilul, proprietarii cu cote, sarcinile, terenul, construcțiile și laturile. Toate se descarcă într-un singur Excel.
- Lista „De urmărit” semnalează cote care nu însumează 1/1, suprafața din acte diferită de cea măsurată, ipoteci, interdicții, construcții fără acte, reglementări urbanistice și lipsa laturilor.
- Datele se citesc exact din tabelele extrasului, fără model AI, și nu se păstrează pe server. Extrasele scanate nu pot fi citite aici.
- Un extras atașat în chat ajunge la model cu datele deja citite corect.
- „Calcule” se numește acum „Unelte”; calculele din coordonate sunt în prima filă.

## 0.7.0 — calcule topografice și șabloane
- **Calcule** (meniul din stânga): suprafață, perimetru, distanțe și orientări în grade centezimale, din coordonate lipite sau din fișier. Rezultatul se descarcă pentru Excel sau ca DXF. Trecerea Stereo 70 ↔ GPS e orientativă (1,5–3 m).
- **În chat:** când întrebarea conține o listă de coordonate, programul calculează exact și pune rezultatul înaintea răspunsului; modelul nu mai face el calculele.
- **Șabloane de întrebări:** 8 gata scrise, comune pentru toți sau personale, cu locuri de completat în [paranteze]. Se deschid din conversația nouă sau din butonul ＋; Tab trece la următorul loc.
- **Setări:** modelele se aleg din listă, buton pentru textul implicit al instrucțiunilor (cu avertizare când e gol) și probă de viteză a modelului.

## 0.6.3 — conversații în paralel
- Poți trece la altă conversație, la Documente sau la una nouă cât timp modelul răspunde. Răspunsul continuă în conversația lui.
- În listă, un punct albastru arată unde se scrie un răspuns, iar unul verde unde e un răspuns nou, necitit.
- Poți pune întrebări în mai multe conversații; dacă modelul e ocupat, ele așteaptă la rând.
- Întrebarea se salvează imediat, nu abia după răspuns. La închiderea paginii în timpul unui răspuns, browserul cere confirmare.

## 0.6.2 — deschiderea colecțiilor
- Reparat: o colecție deschisă a doua oară, sau din rezultatele căutării, nu se mai afișa la clic.
- Colecția răspunde imediat la clic, cu „Se încarcă…” cât vine lista.
- La clicuri rapide rămâne deschisă ultima colecție aleasă, iar o eroare trecătoare de rețea nu mai închide colecția.

## 0.6.1 — meniul de atașare
- Butonul ＋ deschide o listă cu iconițe: Poze, PDF, Plan DXF / DWG, Nor de puncte, Word și text. Fereastra de alegere arată doar fișierele de tipul ales.
- Lista se folosește și din tastatură (săgeți, Enter, Escape) și de pe telefon.

## 0.6.0 — acces din internet, cu 2FA
- Hub-ul poate fi folosit și de acasă, prin serverul web al Server Manager. E oprit până îl activezi din panou: AI → eSurvey AI Hub → Acces din internet (Server Manager 1.46.0).
- Din internet se cer mereu parola și codul 2FA; un cont fără 2FA nu poate intra. Mesajul de eroare nu spune ce a fost greșit.
- În birou rămâne doar parola. O sesiune deschisă în birou nu e valabilă din afară.
- 2FA se activează din birou, la Cont. Dacă pierzi telefonul, îl muți tot din birou, cu parola.
- Încercările greșite se numără după adresa reală a vizitatorului, iar conturile se blochează separat pentru internet și pentru birou.
- Din internet, administrarea conturilor și schimbarea parolei cer din nou codul 2FA.

## 0.5.2 — releveul gata de cotat și de tipărit
- DXF-ul conține stilul de cotare „Plan Releveu”, setat ca stil curent, și `Layout1` pe A4 pe lat, cu setările de tipărire din desenul-model.

## 0.5.1 — releveul după modelul eSurvey
- Simbolurile de uși, ferestre și uși de garaj, culorile, grosimile de linie și formatul (AutoCAD 2004) sunt cele din releveul-model verificat.
- Golurile se măsoară la zidărie: tocul, spaletul și foaia deschisă nu le mai îngustează.
- Ferestrele cu geam plin pe ambele fețe sunt găsite după tocul din grosimea peretelui.
- La ușile de garaj, fața peretelui și marginile golului se iau de lângă panou, nu de deasupra lui.
- Planurile negeoreferențiate cu ușă de garaj sunt așezate cu ea în jos.

## 0.5.0 — releveu DXF din nor de puncte
- Din norul de puncte al unei clădiri atașat în chat, Hub-ul desenează planul releveu în DXF, câte unul pentru fiecare nivel. Se descarcă din butonul „Releveu DXF” de lângă fișier.
- Straturi: Cladiri (pereți închiși), Hasura (gri plin), Usi-Ferestre, PointCloud (punctele secțiunii la 1,2 m, strat oprit). Fără cote, texte sau cartuș.
- Ușile, ferestrele și ușile de garaj sunt citite din golurile pereților; sensul de deschidere e cel real când ușa a fost scanată deschisă.
- Ce e dedus, nu văzut (grosimi, goluri nescanate jos), e scris în datele fișierului, ca listă de verificat.
- Merge pe clădiri cu pereți perpendiculari. Pereții oblici sau curbi nu se desenează încă.

## 0.4.1 — nori de puncte citiți corect
- Clădirile rotite în nor sunt aliniate pe direcția pereților înainte de măsurare și de imagini.
- Pardoseala e găsită și când e aproape acoperită de obiecte; secțiunea orizontală se taie la 1,2 m peste ea, nu prin acoperiș.
- Acoperișurile înclinate sunt recunoscute (pantă, cote jos și sus) și nu mai apar drept planșee.
- Modelul primește grosimile pereților și distanțele libere dintre ei, măsurate din puncte, și a doua secțiune verticală.
- Întinderea norului e marcată clar ca nefiind dimensiunea clădirii.

## 0.4.0 — fișiere în chat
- Butonul ＋ de lângă întrebare atașează poze, PDF, Word și text, planuri DWG/DXF și nori de puncte (E57, LAS, LAZ, PLY, PTS, XYZ). Merge și trăgând fișierele peste conversație sau lipind o captură cu Ctrl+V.
- **Planuri:** straturi, texte, blocuri cu atribute, cote și suprafețele contururilor închise, calculate din geometrie, plus o imagine a planului. DWG are nevoie de ODA File Converter instalat pe server; Hub-ul îl găsește singur.
- **Nori de puncte** (până la 30 GB): dimensiuni, cotele pardoselilor și tavanelor, înălțimi libere, secțiune orizontală la 1,2 m, secțiune verticală și vedere de sus. Originalul nu se păstrează după citire.
- **PDF și poze:** modelele care înțeleg imagini le văd direct; pentru celelalte, textul e citit cu modelul de scanări. Dintr-un document lung se folosesc părțile apropiate de întrebare.
- Un clic pe fișier arată exact ce a citit programul din el. Fișierele sunt vizibile doar celui care le-a atașat și se șterg odată cu conversația.
- Fiecare fișier e citit într-un proces separat, ca unul stricat să nu poată opri Hub-ul.

## 0.3.1
- Documentele pot sta în alt dosar sau pe alt disc, ales din Server Manager → AI → Stocare (de la 1.45.0), care le și mută.
- Dacă discul documentelor lipsește, Hub-ul pornește și merge în continuare fără documente; ele reapar singure când discul revine.

## 0.3.0 — documente
- **Documente:** colecții cu dosare, cu acces pentru toți colegii sau doar pentru cei aleși (citire ori și adăugare). Se încarcă PDF, Word (.docx), text, RTF, HTML și imagini, câte un fișier, mai multe sau un dosar întreg. Un fișier cu același nume devine versiune nouă, iar cel vechi rămâne marcat și nu mai apare la căutare.
- **Procesare:** textul se extrage singur după încărcare. Paginile scanate sunt citite cu modelul de imagini din Ollama (qwen3-vl:8b). Legile se împart pe articole și anexe. Dacă Ollama sau Hub-ul se oprește, procesarea continuă de unde a rămas.
- **Căutare:** după sens (bge-m3) și după cuvinte exacte, în toate colecțiile la care ai acces.
- **Chat pe documente:** alegi colecțiile, iar răspunsul arată documentul, articolul și pagina; fiecare sursă se deschide cu un clic.
- În Administrare → Setări se aleg modelul de căutare și cel care citește scanările.

## 0.2.9
- Certificatul HTTPS include acum și IP-urile serverului din rețeaua locală: https://192.168.50.101:8600 se deschide fără avertisment pe calculatoarele care au certificatul firmei instalat.
- La prima pornire Hub-ul își reface singur certificatul. Certificatul firmei (CA) rămâne același, deci nu trebuie reinstalat nimic pe calculatoare.
- Corectat: dacă numele Windows al serverului se termina în .esurvey.ro, crearea certificatului cădea cu eroare.

## 0.2.8
- data\hub.log se scrie mereu (și când sarcina programată îi dă Hub-ului o consolă ascunsă, caz în care în 0.2.7 jurnalul rămânea gol).

## 0.2.7
- Pornit ca sarcină programată, Hub-ul scrie acum tot ce afișează (inclusiv erorile de la pornire, cu detalii) în data\hub.log.
- Dacă serverul web nu poate porni (de exemplu la boot, când rețeaua nu e gata sau portul e încă ocupat), Hub-ul reîncearcă de până la 20 de ori, la 15 secunde, în loc să se oprească definitiv.

## 0.2.6
- Corectat instalare.ps1: variabila care verifică dacă rulezi ca Administrator (`$admin`) suprascria parametrul `-Admin` (PowerShell nu deosebește literele mari de mici). Efecte: la instalarea din Server Manager primul administrator se crea cu numele „True”, iar actualizarea cădea cu „Parola trebuie să aibă minim 12 caractere”.

## 0.2.5 — 2FA oprit temporar
- Cât timp Hub-ul e în dezvoltare, autentificarea cere doar utilizator și parolă: fără cod 2FA, fără configurarea obligatorie pentru administratori; confirmările din Administrare devin simple „Confirmă”.
- Setarea e `"twofa": false` în data\config.json. Codurile 2FA deja configurate rămân salvate și se folosesc din nou când se pune `true`.

## 0.2.4
- La autentificare numele contului nu mai ține cont de literele mari/mici („Krizza” = „krizza”); nu se pot crea două conturi care diferă doar prin litere mari/mici.

## 0.2.3
- Instalarea nu mai cade la mesajele cu diacritice când ieșirea e redirecționată (instalarea din Server Manager).

## 0.2.2
- Instalare fără întrebări, pornită din Server Manager (AI Hub → Instalează): `instalare.ps1 -Python <python.exe> -Admin <nume>`, cu parola primului administrator în variabila HUB_ADMIN_PASSWORD (nu apare în linia de comandă).
- Primul administrator creat așa își configurează 2FA la prima autentificare; până atunci contul nu poate face nimic altceva.

## 0.2.1
- Portul implicit devine 8600 (8444–8499 le folosește intern Server Manager când adresa publică e activă).

## 0.2.0 — securitate și 2FA
- Hub-ul rulează sub contul Windows LOCAL SERVICE (drepturi reduse), nu ca SYSTEM.
- Drepturi pe dosare: codul poate fi modificat doar de Administratori (înainte moștenea din C:\ dreptul de modificare pentru orice cont Windows); datele doar pentru serviciu și Administratori.
- Acces doar din rețeaua locală verificat și în aplicație, la fiecare cerere (a doua barieră, după firewall).
- Certificat HTTPS emis de autoritatea internă a firmei, pentru hub.esurvey.ro: după instalarea o singură dată a certificatului firmei pe calculatoare (link pe pagina de autentificare), browserul nu mai avertizează. CA-ul poate emite doar pentru esurvey.ro și adrese private.
- 2FA obligatoriu doar pentru administratori; utilizatorii îl pot activa sau dezactiva singuri din „Cont”. Autentificarea cere codul doar celor care au 2FA (în doi pași). Un administrator fără 2FA (ex. după schimbarea rolului) trebuie să-l configureze înainte de orice altceva.

## 0.1.0 — prima versiune
- Aplicație separată de Server Manager, pe portul 8444, doar pentru rețeaua locală.
- Autentificare cu parolă și cod 2FA, conturi proprii cu rolurile administrator și utilizator.
- Chat cu modelele din Ollama (răspuns în timp real, raționament separat, tabele, cod, oprire).
- Conversații salvate pe server pentru fiecare utilizator.
- Administrare: conturi cu cod QR, setări pentru model și instrucțiuni, jurnal de acțiuni.
- Instalare ca sarcină Windows care pornește la boot.
