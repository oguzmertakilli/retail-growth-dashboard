"""Sorudan bilgi okur: kampanya girdileri (indirim, ek dönüş, marj, maliyet, müşteri sayısı, sepet, segment, ülke) ve sorulan hafta.

Yapay zekadan bağımsızdır. src/ask.py bununla, modelin hesaba gönderdiği girdileri sorudakilerle karşılaştırır.
Okunamayan bilgi yok sayılmaz: "loose" veya "vague" olarak döner ve kullanıcıya sorulur.
"""
import re
from dataclasses import dataclass, field
from datetime import date

from src.panel import COUNTRIES

SEGMENT_WORDS = {
    "Şampiyonlar": r"şampiyon\w*|en değerli\w*", "Sadıklar": r"sadık\w*|sadığ\w*", "Gelişenler": r"gelişen\w*", "Tek siparişliler": r"tek sipariş\w*|tek seferlik\w*|bir kez al\w+",
    "Riskteki değerliler": r"risk\w*(?: değerli\w*)?", "Uykudakiler": r"uyku\w*|uyuyan\w*",
}
NAMES = {"segment": "segment", "ulke": "ülke", "musteri": "müşteri sayısı", "ek_oran": "ek dönüş", "kendiliginden_donen": "kendiliğinden dönen", "sepet": "sepet", "marj": "marj", "indirim": "indirim", "iletisim": "iletişim maliyeti"}
DISCOUNT = r"(?:indirim|iskonto|tenzilat|kupon)"
KEYS = {
    "indirim": rf"{DISCOUNT}\w*|ucuz\w*|fiyat\w*", "marj": r"marj\w*|k[âa]r oran\w*|k[âa]r pay\w*|k[âa]rlılı\w*",
    "ek_oran": r"ek|ekstra|fazladan|dön\w*|geri gel\w*|geri kazan\w*|alışveriş\w*|sipariş\w* ver\w*|satın al\w*|yeniden|tekrar\w*|al(?:sa|ırsa)|yanıt ver\w*|ikna\w*",
    "kendiliginden_donen": r"kendiliğinden|zaten|kampanya olmadan|kampanyasız",
    "iletisim": r"(?:kişi|müşteri|mail|e-posta|sms|mesaj|arama) baş\w*|iletişim\w*|maliyet\w*|masraf\w*|harca\w*", "sepet": r"sepet\w*|sipariş (?:tutar|baş)\w*", "musteri": r"(?:müşteri|kişi) sayı\w*",
}
ROLES = {"%": ("indirim", "marj", "ek_oran", "kendiliginden_donen"), "£": ("iletisim", "sepet", "indirim"), "": tuple(KEYS)}
DIGITS = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "dörd": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80, "doksan": 90}
WORD = "(?:" + "|".join(sorted([*DIGITS, "yüz", "bin"], key=len, reverse=True)) + ")"
SPOKEN = rf"{WORD}(?: {WORD})*(?: buçuk)?"
FIGURE = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
N = rf"(?:(?:{FIGURE})(?: bin\b| buçuk\b)?|{SPOKEN})"
TAIL = r"(?:['’]?(?:l[ıiuü]k|n?[ıiuü]n?|s[ıiuü]n?[ıiuüae]?|y?[ıiuüae]|[dt][ae]n?|n[ae])(?![\wçğıöşü]))?"
MONEY = r"(?:sterlin|pound|gbp|£)"
PEOPLE = r"(?:müşteri|kişi|alıcı|firma)"
OFFERS = {  # hesaplayıcıda karşılığı olmayan teklifler
    "bedava kargo": r"(?:(?:bedava|ücretsiz|parasız)\w* (?:kargo|teslimat|gönderi)\w*|(?:kargo|teslimat)\w* (?:bedava|ücretsiz|bizden|benden|parasız)\w*)",
    "kargo": rf"kargo\w*(?: (?:maliyet|ücret|bedel)\w*)?(?: {N} {MONEY}\w*)?",
    "hediye": r"(?:(?:bedava|ücretsiz) )?(?:hediye|numune|ürün hediye)\w*", "çok al az öde kampanyası": r"(?:\d+|\w+) al\w* (?:\d+|\w+) öde\w*",
    "puan": r"(?:sadakat )?puan\w*", "para iadesi": r"para iade\w*|cashback", "taksit": r"taksit\w*", "çekiliş": r"çekiliş\w*", "fiyat artışı": r"\bzam\w*",
}
MONTH = {"ara": 12, "oca": 1, "kas": 11, "eki": 10, "eyl": 9, "ağu": 8, "tem": 7, "haz": 6, "may": 5, "nis": 4, "mar": 3, "şub": 2}
MONTHS = r"(aralı[kğ]|oca[kğ]|kasım|ekim|eylül|ağustos|temmuz|haziran|mayıs|nisan|mart|şubat)"
CHANGE = r"\s*(?:\w+\s+)?(?:düş|art|azal|yüksel|büyü|çık|in(?:se|erse))\w*"


def lower(text: str) -> str:
    return " ".join(text.replace("İ", "i").replace("I", "ı").lower().split())


def value(text: str) -> float:
    """"1.250", "12,5", "3 bin", "yirmi beş", "beş buçuk" -> sayı"""
    m = re.match(FIGURE, text)
    total, part = 0.0, 0.0
    if m:
        d = m.group()
        part = float(d.replace(".", "").replace(",", ".") if "," in d or re.fullmatch(r"\d{1,3}(\.\d{3})+", d) else d)
    for w in text[m.end() if m else 0:].split():
        if w == "bin":
            total, part = total + (part or 1) * 1000, 0
        elif w == "yüz":
            part = (part or 1) * 100
        else:
            part += .5 if w == "buçuk" else DIGITS[w]
    return total + part


@dataclass
class Said:
    values: dict = field(default_factory=dict)  # girdi -> soruda geçen değerler
    vague: dict = field(default_factory=dict)  # girdi -> geçiyor ama değeri okunamıyor; nedeni
    loose: list = field(default_factory=list)  # birimi yazmayan sayılar; yalnızca müşteri sayısı olabilir ("875 şampiyona")
    offers: list = field(default_factory=list)  # hesaplayıcıda karşılığı olmayanlar


def campaign(question: str) -> Said:
    """Sorudaki kampanya bilgileri. Okunan her parça metinden silinir; geriye kalan sayı "loose" olur."""
    said, text = Said(), lower(question)
    add = lambda role, v: said.values.setdefault(role, set()).add(v)  # noqa: E731

    def cut(pattern, use=lambda m: None):
        nonlocal text
        text = re.sub(pattern, lambda m: (use(m), " " * len(m.group()))[1], text)
    for name, p in OFFERS.items():
        cut(rf"\b(?:{p})", lambda m: name in said.offers or said.offers.append(name))
    for name, p in SEGMENT_WORDS.items():
        cut(rf"\b(?:{p})", lambda m: add("segment", name))
    for name in [*COUNTRIES.values(), "İngiltere"]:
        cut(rf"\b{re.escape(lower(name))}(?!\w*(?:ca|ce|ça|çe)\b)['’\w]*", lambda m: add("ulke", "Birleşik Krallık" if name == "İngiltere" else name))
    cut(rf"\b\d{{1,2}}(?:\s*-\s*\d{{1,2}})? {MONTHS}['’\w]*(?: 20\d\d)?|\b{MONTHS}['’\w]*(?: 20\d\d)|\b20\d\d\b(?! *{PEOPLE}| *{MONEY})|\b{N}\.? (?:ay|gün|hafta|yıl|saat|dakika)\w*")
    # sözle anlatılan değerler
    stop = r"(?:ver|yap|uygula|sun|tanı|kullan|et|ol|koy|dağıt)\w*?m[ae](?:den|dan|sem|sam|se|sa|z\w*|yip|yıp|yince|yınca|y[ıi]z)"
    cut(rf"\b{DISCOUNT}(?:s[ıiuü]z\w*|\w* (?:hiç )?(?:{stop}|yok\w*))|\bhiç {DISCOUNT}\w*(?: {stop})?|\b(?:sıfır|0) {DISCOUNT}\w*|\btam fiyat\w*", lambda m: add("indirim", 0.0))
    cut(r"\b(?:masrafsız|maliyetsiz)\w*|\b(?:bedava|ücretsiz|parasız)\w* (?:mail|e-posta|mesaj|sms|ulaş|iletişim|ara)\w*", lambda m: add("iletisim", 0.0))
    cut(r"\b(?:bedava|ücretsiz)\w*", lambda m: said.offers.append("bedava teklif"))
    for role in ("marj", "sepet", "iletisim", "kendiliginden_donen"):  # göreli değişim: yeni değer bilinmiyor
        cut(rf"\b(?:{KEYS[role]})(?: \w+)?? (?:yarı yarıya|yarıya|\w+ kat\w*|ikiye katla\w*)(?: \w+)?|\b(?:{KEYS[role]}) (?:%|yüzde )?{N}(?!['’]?y?[ae]\b)(?: {MONEY})?{CHANGE}", lambda m: said.vague.setdefault(role, "değişimin sonunda kaç olacağı yazmıyor"))
    found = []

    def number(unit, v):
        return lambda m: found.append((m.start(), m.end(), unit, round(v(m), 4)))
    cut(rf"\b(?:her )?({N}) {PEOPLE}\w*[dt][ae]n ({N}){TAIL}", number("%", lambda m: 100 * value(m.group(2)) / max(value(m.group(1)), 1)))
    cut(rf"\b(?!yüz)({WORD})[dt][ae] ({WORD}){TAIL}", number("%", lambda m: 100 * value(m.group(2)) / max(value(m.group(1)), 1)))
    cut(r"\byarı yarıya\b|\byarı(?:s\w*|ya)?\b", number("%", lambda m: 50))
    cut(r"\bçeyre\w*", number("%", lambda m: 25))
    cut(rf"(?:%\s*|\byüzde )({N}){TAIL}|\b({FIGURE})\s*%{TAIL}", number("%", lambda m: value(m.group(1) or m.group(2))))
    cut(rf"£\s*({N}){TAIL}|\b({N})\s*{MONEY}(?:l[ıiuü]k)?\w*", number("£", lambda m: value(m.group(1) or m.group(2))))
    cut(rf"\b({N})\s*(?:peni|pens)\w*", number("£", lambda m: value(m.group(1)) / 100))
    cut(rf"\b({N})\s+(?:tane )?{PEOPLE}(?!\w* baş)\w*", lambda m: add("musteri", value(m.group(1))))
    cut(rf"(?<![\w.,])({FIGURE})(?: bin\b)?{TAIL}", number("", lambda m: value(m.group().split("'")[0].split("’")[0] if " bin" in m.group() else m.group(1))))
    cut(rf"\b(?!bir\b)({SPOKEN})\b", number("söz", lambda m: value(m.group(1))))
    # yan yana, aynı birimden sayılar tek seçenek grubudur: "%10 mu %20 mi"
    groups = []
    for x in sorted(found):
        if groups and groups[-1][-1][2] in (x[2], "", "söz") and re.fullmatch(r"\s*(?:[/\-–]|(?:(?:m[ıiuü]|yoksa|veya|ya da|ile|ve)\b[\s,]*)+)\s*", text[groups[-1][-1][1]:x[0]]):
            groups[-1].append(x)
        else:
            groups.append([x])
    places = {role: [m.span() for m in re.finditer(rf"\b(?:{p})", text)] for role, p in KEYS.items()}

    def far(g, role):
        costs = []
        for a, b in places[role]:
            gap = text[g[-1][1]:a] if a >= g[-1][1] else text[b:g[0][0]]
            costs.append(len(re.findall(r"\w+", gap)) + 3 * len(re.findall(r"[,;:.?!]", gap)))
        return min(costs, default=99)

    def best(i, used):
        if i == len(groups):
            return 0, []
        unit = next((x[2] for x in groups[i] if x[2] in "%£" and x[2]), "")
        limit = 2 if groups[i][0][2] == "söz" else 6
        options = [(100 + (r := best(i + 1, used))[0], [None, *r[1]])]
        for role in ROLES[unit]:
            if role not in used and (d := far(groups[i], role)) <= limit:
                r = best(i + 1, used | {role})
                options.append((d + r[0], [role, *r[1]]))
        return min(options, key=lambda o: o[0])
    for g, role in zip(groups, best(0, frozenset())[1], strict=True):
        if role == "indirim" and any(x[2] == "£" for x in g):
            said.vague[role] = "hesap indirimi sterlin değil yüzde olarak alıyor"
        elif role:
            for x in g:
                add(role, x[3])
        elif any(x[2] in ("%", "£") for x in g):
            for x in g:
                said.vague[("£" if x[2] == "£" else "%") + write("musteri", x[3])] = "hangi girdi olduğu anlaşılmıyor"
        elif g[0][2] != "söz":
            said.loose += [x[3] for x in g]
    if "indirim" not in said.values and re.search(rf"\b{DISCOUNT}", text):
        said.vague.setdefault("indirim", "oranı yazmıyor")
    return said


def same(a, b) -> bool:
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    return abs(a - b) <= (.5 if round(a, 1) != a else .01)  # "üçte biri" = %33,33; 33 de kabul


def write(role: str, v) -> str:
    if isinstance(v, str):
        return v
    n = f"{v:,.2f}".rstrip("0").rstrip(".").replace(",", "_").replace(".", ",").replace("_", ".")
    return f"£{n}" if role in ("iletisim", "sepet") else n if role == "musteri" else f"%{n}"


def mismatches(said: Said, inputs: list[dict]) -> list[str]:
    """Hesabın gerçekten kullandığı girdiler sorudakilerle aynı mı? inputs: aracın "girdiler" listesi."""
    bad, used = [], {x["girdi"]: x for x in inputs}
    for role, x in used.items():
        want = said.values.get(role) or ({v for v in said.loose if same(v, x["deger"])} if role == "musteri" else None)
        if want and not any(same(w, x["deger"]) for w in want):
            bad.append(f"{x['ad']}: soruda {' ve '.join(write(role, w) for w in sorted(want))}, hesapta {write(role, x['deger'])}")
        elif not want and role != "segment" and not same(x["deger"], x["varsayilan"]):
            bad.append(f"{x['ad']}: hesapta {write(role, x['deger'])}, soruda açıkça yazmıyor")
    return bad + [f"{write('musteri', v)}: hangi girdi olduğu anlaşılmıyor" for v in said.loose if not same(v, used["musteri"]["deger"])]


def uncovered(said: Said, runs: list[list[dict]]) -> list[str]:
    """"%10 mu %20 mi" gibi sorularda her seçenek hesaplanmış mı?"""
    used = {}
    for x in (x for inputs in runs for x in inputs):
        used.setdefault(x["girdi"], []).append(x["deger"])
    return [f"{NAMES[role]} {write(role, w)}" for role, want in said.values.items() if role in used for w in sorted(want) if not any(same(w, v) for v in used[role])]


def source(said: Said, x: dict) -> str:
    """Girdinin yanındaki etiket. Kararı model değil, sorunun kendisi verir."""
    if any(same(w, x["deger"]) for w in [*said.values.get(x["girdi"], ()), *(said.loose if x["girdi"] == "musteri" else ())]):
        return "sorudan"
    return "veriden" if x["veri"] else "varsayım"


# --- sorulan hafta -----------------------------------------------------------------------------
def days(question: str, first: date, last: date) -> list[date]:
    """Soruda geçen belirli gün veya haftalar. Yıl yazılmadıysa tahmin dönemindeki yıl kullanılır."""
    text, out = lower(question), []
    year = lambda month: first.year if month >= first.month else last.year  # noqa: E731
    for m in re.finditer(rf"\b(\d{{1,2}})(?:\s*-\s*\d{{1,2}})? {MONTHS}['’a-zçğıöşü]*(?: (20\d\d))?", text):
        month = MONTH[m.group(2)[:3]]
        try:
            out.append(date(int(m.group(3) or year(month)), month, int(m.group(1))))
        except ValueError:
            continue
    if re.search(r"(?<!geçen )\bnoel(?:['’]?de\b| hafta| gün)", text):
        out.append(date(first.year, 12, 25))
    if re.search(r"(?<!geçen )\byılbaşı (?:hafta|gün)", text):
        out.append(date(last.year, 1, 1))
    if re.search(r"\b(?:önümüzdeki|gelecek|bu|ilk) hafta(?!lar)", text):
        out.append(first)
    return list(dict.fromkeys(out))
