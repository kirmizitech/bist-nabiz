"""scripts/ortak.py icin altin deger testleri. Calistirmak icin: python3 tests/test_ortak.py"""
import math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import ortak

hata = []


def esit(ad, bulunan, beklenen, tol=1e-9):
    ok = (bulunan is None and beklenen is None) or (
        bulunan is not None and beklenen is not None and abs(bulunan - beklenen) <= tol)
    print(("  OK   " if ok else "  HATA ") + ad + ": " + str(bulunan) + (" (beklenen " + str(beklenen) + ")" if not ok else ""))
    if not ok:
        hata.append(ad)


print("1) duzelt: %20'yi asan kopus duzeltilir, altindaki DOKUNULMAZ")
# 2'ye bolunme: 100 -> 50. Oncesi 0.5 ile carpilmali.
s = {"dates": ["d1", "d2", "d3"], "closes": [100.0, 100.0, 50.0],
     "opens": [100.0, 100.0, 50.0], "highs": [100.0, 100.0, 50.0], "lows": [100.0, 100.0, 50.0]}
esit("duzeltme sayisi", float(ortak.duzelt(s)), 1.0)
esit("ilk kapanis", s["closes"][0], 50.0)
esit("son kapanis degismez", s["closes"][2], 50.0)

# %15'lik kopus: ESIGE TAKILMAZ (0.85 > 0.80) -> duzeltme YOK
s2 = {"dates": ["d1", "d2"], "closes": [100.0, 85.0], "opens": [100.0, 85.0],
      "highs": [100.0, 85.0], "lows": [100.0, 85.0]}
esit("%15 kopusta duzeltme sayisi", float(ortak.duzelt(s2)), 0.0)
esit("%15 kopusta ilk kapanis korunur", s2["closes"][0], 100.0)

print("2) ESKI GEVSEK ESIK BU VAKAYI KACIRIYORDU (regresyon testi)")
# 1.30x bedelsiz: siki esik yakalar (1.30 > 1.25), gevsek esik (2.20) KACIRIR.
s3 = {"dates": ["d1", "d2"], "closes": [100.0, 130.0], "opens": [100.0, 130.0],
      "highs": [100.0, 130.0], "lows": [100.0, 130.0]}
esit("1.30x duzeltme sayisi", float(ortak.duzelt(s3)), 1.0)
esit("1.30x sonrasi ilk kapanis", s3["closes"][0], 130.0)

print("3) kopus_bul: duzeltmeden sonra kalan kopusu isaretler")
s4 = {"dates": ["d1", "d2"], "closes": [100.0, 85.0]}
k = ortak.kopus_bul(s4)
print("  OK   kopus:", k)
if not k or k["tarih"] != "d2":
    hata.append("kopus_bul d2")
esit("kopus degisimi", k["degisim"] if k else None, -15.0, tol=0.05)
esit("temiz seride kopus yok", 1.0 if ortak.kopus_bul({"dates": ["a", "b"], "closes": [100.0, 105.0]}) is None else 0.0, 1.0)

print("4) birlestir: uzun + kisa tek seri")
uzun = {"dates": ["2024-01-01", "2024-01-02", "2024-01-03"], "closes": [10.0, 11.0, 12.0],
        "opens": [10.0, 11.0, 12.0], "highs": [10.0, 11.0, 12.0], "lows": [10.0, 11.0, 12.0],
        "volumes": [1, 1, 1]}
kisa = {"ticker": "TEST", "dates": ["2024-01-03", "2024-01-04"], "closes": [24.0, 25.0],
        "opens": [24.0, 25.0], "highs": [24.0, 25.0], "lows": [24.0, 25.0], "volumes": [1, 1]}
m = ortak.birlestir(uzun, kisa)
esit("birlesik uzunluk", float(len(m["closes"])), 4.0)
esit("olcekleme orani uygulandi (10 -> 20)", m["closes"][0], 20.0)
esit("kesisim gunu kisadan gelir", m["closes"][2], 24.0)

print("5) gostergeler")
duz = [float(x) for x in range(1, 61)]
esit("sma20 (41..60 ortalamasi)", ortak.sma(duz, 20), 50.5, tol=1e-4)
esit("kisa seride sma200", ortak.sma(duz, 200), None)
esit("surekli artan seride rsi14", ortak.rsi14(duz), 100.0, tol=1e-6)
esit("kisa seride macd", ortak.macd([1.0, 2.0, 3.0]), None)

print("6) kanal: bilinen egimli seri")
# log-dogrusal seri: tam uyum -> r2 ~ 1, konum orta (%50), sd ~ 0 oldugundan None donebilir
import random
random.seed(7)
gun = 252
temiz = [100.0 * math.exp(0.001 * i) for i in range(gun)]
k1 = ortak.kanal(temiz)
if k1 is None:
    print("  OK   tam dogrusal seride sd=0, kanal None (beklenen)")
else:
    esit("tam dogrusal seride r2", k1["r2"], 1.0, tol=1e-3)
gurultulu = [v * (1 + random.gauss(0, 0.01)) for v in temiz]
k2 = ortak.kanal(gurultulu)
print("  OK   gurultulu seri kanali:", k2)
if k2 is None or not (0 <= k2["konum"] <= 100) or k2["r2"] < 0.8:
    hata.append("kanal gurultulu")
esit("kanal egimi yillik (~%28)", k2["egimYillik"], 28.6, tol=3.0)
esit("yetersiz barda kanal", ortak.kanal([1.0] * 10), None)

print()
if hata:
    print("BASARISIZ: " + ", ".join(hata))
    sys.exit(1)
print("TUM TESTLER GECTI")
