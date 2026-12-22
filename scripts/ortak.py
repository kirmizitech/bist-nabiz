"""Ortak hesaplar: butun is akislari ve ajanlar bunu kullanir.

Neden: ayni hesap deponun bes ayri yerinde, iki farkli esikle kopyalanmisti:
  daily.yml:346      back_adjust   esik 0.45 / 2.20   (gevsek)
  analytics.yml:84   back_adjust   esik 0.45 / 2.20   (gevsek)
  levels.yml:149     back_adjust   esik 0.45 / 2.20   (gevsek)
  levels.yml:247     uzun_duzelt   esik 0.80 / 1.25   (siki)
  radar_core.py:40   duzelt        esik 0.80 / 1.25   (siki)
  firsat_core.py:157 duzelt        esik 0.80 / 1.25   (siki)
Sonuc: data/series, data/latest.json ve data/levels.json gevsek esikle, data/uzun,
data/radar.json ve data/firsat.json siki esikle duzeltilmis seriler uzerinde calisiyordu.
Ayni hissenin GECMIS fiyatlari iki dosyada farkli olabiliyordu; bu da 52 hafta ucu,
200 gunluk ortalama, 12 aylik guc ve kanal gibi uzun pencereli her olcumu etkiler.

Dogru esik SIKI olandir ve gerekcesi veridedir: BIST'te gunluk fiyat limiti %10'dur,
yani kapanistan kapanisa %20'yi asan bir kopus fiyat hareketi olamaz; kurumsal islemdir
(bedelsiz, bolunme, sermaye azaltimi). Gevsek esik (%55 - %120) bu islemlerin buyuk
kismini KACIRIR.

ONEMLI: duzeltme her kopusu yakalayamaz. %10 ile %20 arasindaki kopuslar ne gevsek ne
siki esige takilir; bunlar icin `kopus_bul()` kullanilir ve ilgili hisse isaretlenir.
Isaretli hissede uzun pencereli olcumler guvenilmez; tuketici bunu yazmak zorundadir.
"""

import math

# BIST gunluk fiyat limiti %10. Kapanistan kapanisa %20'yi asan kopus kurumsal islemdir.
DUZELTME_ALT = 0.80
DUZELTME_UST = 1.25
# Duzeltmeden SONRA hala %11'i asan gun kalirsa seride yakalanamamis bir islem vardir.
KOPUS_ESIK = 11.0

ALANLAR = ("closes", "opens", "highs", "lows")


def duzelt(seri, alanlar=ALANLAR):
    """Bedelsiz / bolunme duzeltmesi. Seriyi YERINDE degistirir, duzeltme sayisini doner.

    Sondan basa gidilir; esigin disinda bir oran bulununca o gunden ONCEKI tum
    fiyatlar oranla carpilir. Hacim olcek degistirmez, dokunulmaz.
    """
    c = seri["closes"]
    n = 0
    for i in range(len(c) - 2, -1, -1):
        if not c[i] or c[i] <= 0 or not c[i + 1]:
            continue
        r = c[i + 1] / c[i]
        if r < DUZELTME_ALT or r > DUZELTME_UST:
            for k in alanlar:
                a = seri.get(k)
                if not a:
                    continue
                for j in range(i + 1):
                    if a[j] is not None:
                        a[j] = a[j] * r
            n += 1
    return n


def kopus_bul(seri):
    """Duzeltmeden sonra kalan, fiyat limitiyle acıklanamayan ilk gunu doner.

    Doner: {"tarih", "degisim"} ya da None. Dolu donuyorsa o seride yakalanamamis bir
    kurumsal islem vardir ve uzun pencereli olcumler (52 hafta, 200 gun, 12 aylik guc,
    kanal) guvenilmez.
    """
    c = seri["closes"]
    d = seri.get("dates") or []
    for i in range(1, len(c)):
        if not c[i - 1] or c[i - 1] <= 0 or not c[i]:
            continue
        ch = (c[i] / c[i - 1] - 1) * 100
        if abs(ch) > KOPUS_ESIK:
            return {"tarih": d[i] if i < len(d) else "", "degisim": round(ch, 1)}
    return None


def birlestir(uzun, kisa):
    """data/uzun ile data/series'i tek seriye baglar (uzun once, kisa sonra).

    Kesisim gununde kapanislar farkliysa uzun kisim oranla olceklenir. Boylece
    kanal ve momentum gibi uzun pencereli olcumler 130 bar yerine ~1250 bar gorur.
    """
    d0 = kisa["dates"][0]
    ud = uzun.get("dates") or []
    if not ud or ud[0] >= d0:
        return kisa
    j = next((k for k, d in enumerate(ud) if d >= d0), len(ud))
    oran = 1.0
    if j < len(ud) and ud[j] == d0 and uzun["closes"][j]:
        oran = kisa["closes"][0] / uzun["closes"][j]
    out = {"ticker": kisa.get("ticker"), "asof": kisa.get("asof")}
    for k in ("dates", "closes", "opens", "highs", "lows", "volumes"):
        onc = list((uzun.get(k) or [])[:j])
        if k in ALANLAR:
            onc = [x * oran if x is not None else None for x in onc]
        out[k] = onc + list(kisa.get(k) or [])
    return out


# ------------------------------------------------------------------ gostergeler

def sma(c, p):
    return round(sum(c[-p:]) / p, 4) if len(c) >= p else None


def ema(v, p):
    k = 2 / (p + 1)
    e = sum(v[:p]) / p
    out = [e]
    for x in v[p:]:
        e = x * k + e * (1 - k)
        out.append(e)
    return out


def rsi14(c, p=14):
    if len(c) < p + 1:
        return None
    d = [b - a for a, b in zip(c[:-1], c[1:])]
    g = [max(x, 0.0) for x in d]
    l = [max(-x, 0.0) for x in d]
    ag, al = sum(g[:p]) / p, sum(l[:p]) / p
    for i in range(p, len(d)):
        ag = (ag * (p - 1) + g[i]) / p
        al = (al * (p - 1) + l[i]) / p
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return round(100 - 100 / (1 + ag / al), 2)


def macd(c, f=12, s=26, g=9):
    if len(c) < s + g:
        return None
    ef, es = ema(c, f), ema(c, s)
    ef = ef[len(ef) - len(es):]
    line = [a - b for a, b in zip(ef, es)]
    if len(line) < g:
        return None
    sig = ema(line, g)
    return {"macd": round(line[-1], 4), "signal": round(sig[-1], 4),
            "hist": round(line[-1] - sig[-1], 4)}


# ------------------------------------------------------------------ kanal

KANAL_PENCERE = 252
KANAL_SD = 2.0


def kanal(closes, pencere=KANAL_PENCERE, sd_kat=KANAL_SD):
    """log fiyat uzerinde regresyon kanali. Yalnizca verilen diziyle hesaplar;
    one bakmaz. Olculemezse None."""
    if len(closes) < pencere:
        pencere = len(closes)
    seg = closes[-pencere:]
    if pencere < 30 or any(v is None or v <= 0 for v in seg):
        return None
    y = [math.log(v) for v in seg]
    n = len(y)
    mx = (n - 1) / 2.0
    my = sum(y) / n
    sxx = sum((j - mx) ** 2 for j in range(n))
    if sxx <= 0:
        return None
    b = sum((j - mx) * (y[j] - my) for j in range(n)) / sxx
    a = my - b * mx
    ss = sum((y[j] - (a + b * j)) ** 2 for j in range(n))
    tot = sum((v - my) ** 2 for v in y)
    if ss <= 0 or tot <= 0:
        return None
    sd = math.sqrt(ss / (n - 2))
    if sd <= 0:
        return None
    f = a + b * (n - 1)
    ust, alt = f + sd_kat * sd, f - sd_kat * sd
    return {"pencere": n,
            "konum": round((y[-1] - alt) / (ust - alt) * 100, 1),
            "r2": round(1 - ss / tot, 3),
            "egimYillik": round((math.exp(b * 252) - 1) * 100, 1),
            "ust": round(math.exp(ust), 4),
            "orta": round(math.exp(f), 4),
            "alt": round(math.exp(alt), 4)}


# ------------------------------------------------------------------ arsiv okuyucu

def _islemleri_oku(kok):
    """data/kurumsal_islem.csv -> {kod: [(tarih, oran), ...]}"""
    import csv, os
    p = os.path.join(kok, "data/kurumsal_islem.csv")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, newline="", encoding="utf-8") as fh:
        oku = csv.DictReader(fh)
        if oku.fieldnames and oku.fieldnames[:3] != ["kod", "tarih", "oran"]:
            raise ValueError("kurumsal_islem.csv bozuk: ilk satir baslik degil (%s). "
                             "Basliksiz satir eklenmis olabilir." % oku.fieldnames)
        for r in oku:
            try:
                out.setdefault(r["kod"], []).append((r["tarih"], float(r["oran"])))
            except (TypeError, ValueError, KeyError):
                continue
    for v in out.values():
        v.sort()
    return out


def fiyat_oku(kok, kod=None, bas=None, bit=None, duzeltilmis=True):
    """Ekle-only arsivden seri okur. Tek kod icin seri sozlugu, cok kod icin {kod: seri}.

    duzeltilmis=True ise kurumsal islemler OKUMA ANINDA uygulanir: arsivdeki ham fiyat
    hic degismez, duzeltme burada hesaplanir. Boylece bugunku bir bedelsiz gecmisi
    yeniden yazmaz, yalnizca okunan seriyi degistirir.
    """
    import csv, os
    p = os.path.join(kok, "data/fiyat.csv")
    if not os.path.exists(p):
        raise FileNotFoundError("arsiv yok: " + p + " (once: python3 scripts/arsiv.py kur)")
    kodlar = {kod} if isinstance(kod, str) else (set(kod) if kod else None)
    ham = {}
    with open(p, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            k = r["kod"]
            if kodlar and k not in kodlar:
                continue
            t = r["tarih"]
            if (bas and t < bas) or (bit and t > bit):
                continue
            ham.setdefault(k, []).append(r)
    islemler = _islemleri_oku(kok) if duzeltilmis else {}
    out = {}
    for k, satirlar in ham.items():
        satirlar.sort(key=lambda r: r["tarih"])
        s = {"ticker": k, "dates": [], "opens": [], "highs": [], "lows": [],
             "closes": [], "volumes": []}
        for r in satirlar:
            s["dates"].append(r["tarih"])
            for ad, alan in (("a", "opens"), ("y", "highs"), ("d", "lows"), ("k", "closes")):
                v = r.get(ad)
                s[alan].append(float(v) if v not in ("", None) else None)
            v = r.get("hacim")
            s["volumes"].append(float(v) if v not in ("", None) else 0)
        if duzeltilmis:
            for tarih, oran in islemler.get(k, []):
                if oran <= 0:
                    continue
                kesim = next((i for i, d in enumerate(s["dates"]) if d >= tarih), None)
                if kesim is None or kesim == 0:
                    continue
                for alan in ALANLAR:
                    a = s[alan]
                    for j in range(kesim):
                        if a[j] is not None:
                            a[j] = a[j] * oran
        out[k] = s
    if isinstance(kod, str):
        return out.get(kod)
    return out
