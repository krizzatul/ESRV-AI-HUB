"""Scrierea cu diacritice a străzilor și a prenumelor: extrasele, PAD-ul și nomenclatoarele nu le au, iar în piese se scriu corect.

Se schimbă doar cuvintele cunoscute, a căror scriere e sigură. Restul rămâne ca în sursă: numele de familie nu se ghicesc."""
import re
import unicodedata

from . import localitati

STRAZI = """Alunișului, Albăstrelelor, Argeșului, Arțarului, Arțarilor, Băii, Bălcescu, Bărăganului, Bistriței, Brâncoveanu, Brâncuși, Brăilei, Brândușei, Brândușelor, 
București, Bucureștiului, Câmpiei, Câmpului, Caișilor, Cetății, Chișinăului, Ciocârliei, Cireșului, Cireșilor, Cișmelei, Cișmigiului, Cloșca, Coșbuc, Constanței, Crângului, Creangă, Crișan, Crișului,
Dâmboviței, Dorobanți, Dorobanților, Dragoș, Dumbrăvii, Dunării, Făgetului, Făgărașului, Fântânii, Fântânilor, Fântânele, Frăsinetului, Gârlei, Gării, Grădinii, Grădinilor, Grădinarilor, Grădiniței, Grănicerilor, Grâului,
Grivița, Griviței, Hașdeu, Hârșovei, Hațegului, Ialomiței, Înfrățirii, Înfloririi, Învățătorului, Învățătorilor, Independenței, Înfrățirea, Kogălniceanu, Lăcrămioarelor, Lăcrimioarelor, Libertății, Liniștii, Luceafărului, Luptătorilor,
Măceșului, Măceșilor, Măgurii, Mărășești, Mărășeștilor, Mărăști, Mărăștilor, Mărgăritarului, Mărului, Mărțișorului, Măslinului, Măslinilor, Micșunelelor, Mioriței, Moților, Mureșului, Mușețelului, Năvodari, Năvodarilor, 
Olteniței, Pădurarului, Pădurii, Păcii, Păltinișului, Păpădiei, Păstorului, Păstorilor, Păunilor, Păunului, Pescărușului, Pescărușilor, Plăieșilor, Poștei, Poștașului, Primăriei, Primăverii, Porumbiței, Răchitei, Rândunelelor, Rândunicii, Răscoalei, Răsăritului, Rășinarilor, Războieni, Românilor, Rotașilor, 
Sănătății, Salcâmului, Salcâmilor, Sălciilor, Scărișoarei, Școala, Școlii, Școlilor, Secerișului, Semănătorilor, Siliștei, Someșului, Speranței, Stâncii, Stânei, Stânjeneilor, Stânjenelului, Străjerului, Strămoșilor, Șoimilor, Șoimului, Șaguna, Șincai, Șerban, Ștefan, Ștefăniță, Ștrandului,
Tăbăcarilor, Târgului, Tâmplarilor, Timișoara, Timișoarei, Timișului, Țăranilor, Țărmului, Țepeș, Țesătorilor, Unității, Văii, Vânători, Vânătorilor, Vânătorului, Vântului, Văcărescu, Văcărești, Vârfului, Vișinului, Vișinilor, Vlahuță, Zânelor, Zăvoiului"""
PRENUME = """Anișoara, Ancuța, Aurică, Brândușa, Cătălin, Cătălina, Codruț, Codruța, Constanța, Costică, Crenguța, Dănuț, Dănuța, Dragoș, Dumitrița, Fănel, Fănică, Fănuș, Gheorghiță, Georgică, Ghiță, Ionuț, Lăcrămioara, Lăcrimioara, Laurențiu, Laurenția,
Lenuța, Lucreția, Mădălin, Mădălina, Măriuca, Marița, Mihăiță, Mitică, Nicușor, Nuța, Petrică, Petruța, Răducu, Răzvan, Rareș, Sănduța, Smărăndița, Steluța, Șerban, Șerbănică, Ștefan, Ștefana, Ștefania, Ștefăniță, Ștefănuț, Tănase, Tănța, Zoița"""


def _key(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def _words(text: str) -> dict:
    return {_key(w): w for w in re.findall(r"\w+", text) if not w.isascii()}


_STRAZI, _PRENUME = _words(STRAZI), _words(PRENUME)
_FEL = {"sos": "Șos", "soseaua": "Șoseaua", "piata": "Piața"}


def _put(text: str, known: dict) -> str:
    def one(m):
        w = m[0]
        good = known.get(_key(w)) or known.get(_key(w[0] + w[1:].replace("î", "a").replace("Î", "A")))      # „Vîntului”, scrierea veche
        return w if not good else good.upper() if w.isupper() and len(w) > 1 else good if w[0].isupper() else good.lower()
    return re.sub(r"[^\W\d_]+", one, text)


def strazi(text: str) -> str:
    """„Str. Ciresilor Nr. 9” → „Str. Cireșilor Nr. 9”. Se uită doar la numele de după felul arterei, până la număr sau la virgulă."""
    def one(m):
        kind = _FEL.get(_key(m[1]), m[1])
        name = re.sub(rf"(?i)(?<![\w-])(?:{localitati._NAMES})(?![\w-])", lambda x: localitati.dia(x[0]), m[3])
        return (kind.upper() if m[1].isupper() else kind) + m[2] + _put(name, _STRAZI)
    return re.sub(r"(?i)\b(str|strada|bd|bdul|b-dul|bulevardul|alee|aleea|[sșş]os|[sșş]oseaua|calea|drumul|intrarea|pia[tțţ]a|splaiul|fundătura|fundatura|prelungirea)\b(\.?\s*)((?:(?!\bnr\b)[^,;()\d])+)", one, text)


def text(t: str) -> str:
    """Adresele: localitatea și strada."""
    return strazi(localitati.spelled(t))


def vecin(t: str) -> str:
    """Un vecin din plan: „propr. Popescu Stefan”, „IE 1 (Str. Garii)”."""
    return _put(text(t), _PRENUME) if re.search(r"(?i)\b(propr|mo[sșş]t|vecin|def)", t) else text(t)
