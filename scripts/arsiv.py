"""Ekle-only fiyat arsivi. Kaynak sistemler veri vermeyi birakirsa kayip yasanmasin diye.

TASARIM KARARLARI (gerekceleriyle):

1) EKLE-ONLY. Bir (kod, tarih) satiri bir kez yazildiktan sonra ASLA degistirilmez.
   Yeni cekim farkli bir deger getirirse satir degistirilmez; fark `fiyat_revizyon.csv`
   dosyasina kaydedilir. Boylece kaynagin sessiz revizyonu arsivi bozmaz, gorunur olur.

2) ARSIV DUZELTILMEMIS FIYAT TUTAR. Bolunme duzeltmesi GERIYE DONUK calisir: bugunku bir
   bedelsiz, tum gecmisi yeniden yazar. Duzeltilmis fiyat saklanirsa her kurumsal islem
   arsivi yeniden yazar, yani ekle-only olamaz. Bu yuzden arsiv geldigi gibi fiyati tutar;
   kurumsal islemler `kurumsal_islem.csv` dosyasinda ayri durur; duzeltme OKUMA ANINDA
   uygulanir (ortak.fiyat_oku(duzeltilmis=True)). Yan fayda: deponun bes yerindeki iki
   farkli duzeltme esigi problemi kalici olarak biter, cunku duzeltme tek yerde ve
   tek esikle yapilir.

3) SAGLIK RAPORU. Her calismada kapsam, satir sayisi, hisse basina ilk/son tarih ve
   hafta ici bosluklar olculur. Kapsam DUSERSE ya da bir hissenin son tarihi geride
   kalirsa uyari uretilir -- kaynak sessizce kesilirse bunu fark etmenin tek yolu budur.

4) t0 TEMELI. Depodaki mevcut seriler (data/series, data/uzun) gecmiste kismen
   duzeltilmis durumda ve ham hallerine artik ulasilamiyor. Bu yuzden ilk yukleme
   `kaynak=t0-depo` ile isaretlenir: "bu satirlar arsiv kurulmadan onceki haliyle
   devralindi" demektir. Bu tarihten SONRA eklenen satirlar ham olarak girer.

Kullanim:
  python3 scripts/arsiv.py kur   <kok>   # ilk yukleme: series + uzun -> fiyat.csv
  python3 scripts/arsiv.py ekle  <kok>   # gunluk: yeni gunleri ekler, revizyonlari kaydeder
  python3 scripts/arsiv.py saglik <kok>  # yalnizca saglik raporu
"""
import csv, json, os, sys, hashlib
from datetime import date, datetime, timedelta, timezone

ARSIV = "data/fiyat.csv"
REVIZYON = "data/fiyat_revizyon.csv"
ISLEM = "data/kurumsal_islem.csv"
SAGLIK = "data/arsiv_saglik.json"

BASLIK = ["kod", "tarih", "a", "y", "d", "k", "hacim", "kaynak", "eklendi"]
REV_BASLIK = ["kod", "tarih", "alan", "eski", "yeni", "farkYuzde", "kaynak", "tespit"]
ISLEM_BASLIK = ["kod", "tarih", "oran", "degisimYuzde", "tespit", "not"]

# BIST gunluk fiyat limiti %10; kapanistan kapanisa %20'yi asan kopus kurumsal islemdir.
ISLEM_ALT, ISLEM_UST = 0.80, 1.25
# Revizyon sayilmasi icin gereken en kucuk gorece fark (yuvarlama gurultusunu elemek icin)
REV_TOLERANS = 1e-6


def _yol(kok, ad):
    return os.path.join(kok, ad)


def arsiv_oku(kok):
    """{(kod, tarih): satir} doner."""
    p = _yol(kok, ARSIV)
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[(r["kod"], r["tarih"])] = r
    return out


def arsiv_yaz(kok, kayitlar):
    """Tamamini kod, tarih sirasiyla yazar. Satir ICERIKLERI degistirilmez."""
    p = _yol(kok, ARSIV)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=BASLIK)
        w.writeheader()
        for anahtar in sorted(kayitlar):
            w.writerow(kayitlar[anahtar])


def dosya_hazirla(kok, ad, baslik):
    """Dosya yoksa YALNIZCA basligini yazar.

    Neden: ilk calismada hic kurumsal islem bulunmazsa dosya hic olusmuyordu; sonra
    biri elle basliksiz bir satir eklediginde csv.DictReader o satiri BASLIK sanip
    sessizce yutuyordu. Dosya her zaman basligiyla var olsun.
    """
    p = _yol(kok, ad)
    if os.path.exists(p):
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        csv.DictWriter(fh, fieldnames=baslik).writeheader()


def _ekle_satir(kok, ad, baslik, satirlar):
    dosya_hazirla(kok, ad, baslik)
    if not satirlar:
        return
    p = _yol(kok, ad)
    with open(p, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=baslik)
        for s in satirlar:
            w.writerow(s)


def seri_topla(kok):
    """data/uzun + data/series -> {kod: {tarih: (a,y,d,k,hacim)}}. Uzun once, series ustune."""
    out = {}
    for klasor in ("data/uzun", "data/series"):
        d = _yol(kok, klasor)
        if not os.path.isdir(d):
            continue
        for ad in sorted(os.listdir(d)):
            if not ad.endswith(".json"):
                continue
            kod = ad[:-5]
            try:
                with open(os.path.join(d, ad), encoding="utf-8") as fh:
                    s = json.load(fh)
            except Exception:
                continue
            g = out.setdefault(kod, {})
            dates = s.get("dates") or []
            for i, t in enumerate(dates):
                def al(k):
                    a = s.get(k) or []
                    return a[i] if i < len(a) and a[i] is not None else None
                k = al("closes")
                if k is None:
                    continue
                g[t] = (al("opens"), al("highs"), al("lows"), k, al("volumes"))
    return out


def kurumsal_islem_bul(kayitlar, kok, mevcut):
    """Arsivdeki ham kapanislardan kurumsal islem adaylarini cikarir.
    Yalnizca YENI olanlari doner; mevcut dosyadakiler tekrar eklenmez."""
    seri = {}
    for (kod, tarih), r in kayitlar.items():
        try:
            seri.setdefault(kod, []).append((tarih, float(r["k"])))
        except (TypeError, ValueError):
            continue
    yeni = []
    bugun = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for kod, v in seri.items():
        v.sort()
        for i in range(1, len(v)):
            onceki, simdi = v[i - 1][1], v[i][1]
            if onceki <= 0:
                continue
            oran = simdi / onceki
            if oran < ISLEM_ALT or oran > ISLEM_UST:
                if (kod, v[i][0]) in mevcut:
                    continue
                yeni.append({"kod": kod, "tarih": v[i][0], "oran": round(oran, 6),
                             "degisimYuzde": round((oran - 1) * 100, 2),
                             "tespit": bugun,
                             "not": "otomatik: kapanistan kapanisa %20 disi kopus"})
    return yeni


def islem_oku(kok):
    p = _yol(kok, ISLEM)
    out = set()
    if not os.path.exists(p):
        return out
    with open(p, newline="", encoding="utf-8") as fh:
        oku = csv.DictReader(fh)
        if oku.fieldnames and oku.fieldnames[:2] != ISLEM_BASLIK[:2]:
            raise ValueError("%s bozuk: ilk satir baslik degil (%s). Basliksiz satir "
                             "eklenmis olabilir." % (ISLEM, oku.fieldnames))
        for r in oku:
            out.add((r["kod"], r["tarih"]))
    return out


def saglik(kok, kayitlar, onceki=None):
    per = {}
    for (kod, tarih), r in kayitlar.items():
        g = per.setdefault(kod, {"satir": 0, "ilk": tarih, "son": tarih})
        g["satir"] += 1
        if tarih < g["ilk"]:
            g["ilk"] = tarih
        if tarih > g["son"]:
            g["son"] = tarih
    sonlar = sorted(g["son"] for g in per.values())
    enYeni = sonlar[-1] if sonlar else None
    uyari = []
    # hafta ici bosluk: son 30 gunde eksik is gunu
    for kod, g in per.items():
        if enYeni and g["son"] < enYeni:
            gun = (date.fromisoformat(enYeni) - date.fromisoformat(g["son"])).days
            if gun >= 3:
                uyari.append("%s son %s tarihinde kalmis (%d gun geride)" % (kod, g["son"], gun))
    if onceki:
        dusen = [k for k in onceki.get("hisseler", {}) if k not in per]
        if dusen:
            uyari.append("ARSIVDEN DUSEN HISSE: " + ", ".join(sorted(dusen)))
        eskiSatir = onceki.get("toplamSatir") or 0
        if len(kayitlar) < eskiSatir:
            uyari.append("SATIR SAYISI DUSTU: %d -> %d" % (eskiSatir, len(kayitlar)))
    ozet = hashlib.sha256(
        ("|".join("%s:%s:%d" % (k, per[k]["son"], per[k]["satir"]) for k in sorted(per))).encode()
    ).hexdigest()[:16]
    return {"guncelleme": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "toplamSatir": len(kayitlar), "kapsam": len(per), "enYeniTarih": enYeni,
            "ozetSha": ozet, "uyarilar": uyari,
            "hisseler": {k: per[k] for k in sorted(per)}}


def komut_kur(kok):
    for ad, b in ((REVIZYON, REV_BASLIK), (ISLEM, ISLEM_BASLIK)):
        dosya_hazirla(kok, ad, b)
    mevcut = arsiv_oku(kok)
    if mevcut:
        print("arsiv zaten var (%d satir); 'ekle' kullan" % len(mevcut))
        return 1
    bugun = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    seri = seri_topla(kok)
    kayitlar = {}
    for kod, g in seri.items():
        for tarih, (a, y, d, k, v) in g.items():
            kayitlar[(kod, tarih)] = {"kod": kod, "tarih": tarih, "a": a, "y": y, "d": d,
                                      "k": k, "hacim": v, "kaynak": "t0-depo", "eklendi": bugun}
    arsiv_yaz(kok, kayitlar)
    yeni = kurumsal_islem_bul(kayitlar, kok, islem_oku(kok))
    _ekle_satir(kok, ISLEM, ISLEM_BASLIK, yeni)
    s = saglik(kok, kayitlar)
    with open(_yol(kok, SAGLIK), "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=1)
    print("kuruldu: %d satir, %d hisse, en yeni %s" % (s["toplamSatir"], s["kapsam"], s["enYeniTarih"]))
    print("kurumsal islem adayi: %d" % len(yeni))
    return 0


def komut_ekle(kok):
    for ad, b in ((REVIZYON, REV_BASLIK), (ISLEM, ISLEM_BASLIK)):
        dosya_hazirla(kok, ad, b)
    kayitlar = arsiv_oku(kok)
    onceki = None
    if os.path.exists(_yol(kok, SAGLIK)):
        with open(_yol(kok, SAGLIK), encoding="utf-8") as fh:
            onceki = json.load(fh)
    bugun = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    seri = seri_topla(kok)
    eklenen, revizyon = 0, []
    for kod, g in seri.items():
        for tarih, (a, y, d, k, v) in g.items():
            anahtar = (kod, tarih)
            if anahtar not in kayitlar:
                kayitlar[anahtar] = {"kod": kod, "tarih": tarih, "a": a, "y": y, "d": d,
                                     "k": k, "hacim": v, "kaynak": "cekim", "eklendi": bugun}
                eklenen += 1
                continue
            # VAR OLAN SATIR DEGISTIRILMEZ; fark varsa kaydedilir
            eski = kayitlar[anahtar]
            for alan, deger in (("a", a), ("y", y), ("d", d), ("k", k)):
                try:
                    e = float(eski[alan]) if eski[alan] not in ("", None) else None
                except ValueError:
                    e = None
                if e is None or deger is None:
                    continue
                if abs(e - deger) > max(abs(e), 1.0) * REV_TOLERANS:
                    revizyon.append({"kod": kod, "tarih": tarih, "alan": alan,
                                     "eski": e, "yeni": deger,
                                     "farkYuzde": round((deger / e - 1) * 100, 4) if e else "",
                                     "kaynak": "cekim", "tespit": bugun})
    arsiv_yaz(kok, kayitlar)
    _ekle_satir(kok, REVIZYON, REV_BASLIK, revizyon)
    yeni = kurumsal_islem_bul(kayitlar, kok, islem_oku(kok))
    _ekle_satir(kok, ISLEM, ISLEM_BASLIK, yeni)
    s = saglik(kok, kayitlar, onceki)
    with open(_yol(kok, SAGLIK), "w", encoding="utf-8") as fh:
        json.dump(s, fh, ensure_ascii=False, indent=1)
    print("eklenen %d satir | revizyon %d | yeni kurumsal islem %d" % (eklenen, len(revizyon), len(yeni)))
    print("arsiv: %d satir, %d hisse, en yeni %s" % (s["toplamSatir"], s["kapsam"], s["enYeniTarih"]))
    for u in s["uyarilar"]:
        print("  UYARI: " + u)
    return 0


def komut_saglik(kok):
    kayitlar = arsiv_oku(kok)
    s = saglik(kok, kayitlar)
    print(json.dumps({k: v for k, v in s.items() if k != "hisseler"}, ensure_ascii=False, indent=1))
    return 0


def main():
    komut = sys.argv[1] if len(sys.argv) > 1 else "saglik"
    kok = sys.argv[2] if len(sys.argv) > 2 else "."
    return {"kur": komut_kur, "ekle": komut_ekle, "saglik": komut_saglik}[komut](kok)


if __name__ == "__main__":
    sys.exit(main())
