"""Ekle-only arsiv testleri. Calistirmak: python3 tests/test_arsiv.py"""
import csv, json, os, shutil, sys, tempfile
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "scripts"))
import arsiv, ortak

hata = []


def kontrol(ad, kosul, ayrinti=""):
    print(("  OK   " if kosul else "  HATA ") + ad + ((" -> " + str(ayrinti)) if ayrinti and not kosul else ""))
    if not kosul:
        hata.append(ad)


def seri_yaz(kok, klasor, kod, dates, closes):
    d = os.path.join(kok, klasor)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, kod + ".json"), "w", encoding="utf-8") as fh:
        json.dump({"ticker": kod, "dates": dates, "closes": closes,
                   "opens": closes, "highs": closes, "lows": closes,
                   "volumes": [100] * len(closes)}, fh)


kok = tempfile.mkdtemp()
try:
    G = ["2026-01-05", "2026-01-06", "2026-01-07"]
    seri_yaz(kok, "data/series", "AAA", G, [10.0, 11.0, 12.0])

    print("1) kur: arsiv ve yardimci dosyalar basligiyla olusur")
    arsiv.komut_kur(kok)
    for ad in ("data/fiyat.csv", "data/kurumsal_islem.csv", "data/fiyat_revizyon.csv", "data/arsiv_saglik.json"):
        kontrol("olustu: " + ad, os.path.exists(os.path.join(kok, ad)))
    with open(os.path.join(kok, "data/kurumsal_islem.csv"), encoding="utf-8") as fh:
        kontrol("kurumsal_islem.csv basligi var", fh.readline().startswith("kod,tarih,oran"))

    print("2) ekle: ayni veride hicbir sey degismez")
    once = open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8").read()
    arsiv.komut_ekle(kok)
    sonra = open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8").read()
    kontrol("arsiv ayni kaldi", once == sonra)

    print("3) EKLE-ONLY: kaynak gecmisi revize ederse arsiv DEGISMEZ, fark kaydedilir")
    seri_yaz(kok, "data/series", "AAA", G, [10.0, 11.0, 99.0])
    arsiv.komut_ekle(kok)
    satirlar = list(csv.DictReader(open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8")))
    son = [r for r in satirlar if r["tarih"] == "2026-01-07"][0]
    kontrol("arsivdeki deger korundu (12.0)", float(son["k"]) == 12.0, son["k"])
    rev = list(csv.DictReader(open(os.path.join(kok, "data/fiyat_revizyon.csv"), encoding="utf-8")))
    kontrol("revizyon kaydedildi", len(rev) >= 1 and rev[0]["kod"] == "AAA", rev)
    kontrol("revizyon eski/yeni dogru", rev and float(rev[0]["eski"]) == 12.0 and float(rev[0]["yeni"]) == 99.0)

    print("4) yeni islem gunu eklenir")
    seri_yaz(kok, "data/series", "AAA", G + ["2026-01-08"], [10.0, 11.0, 12.0, 12.5])
    arsiv.komut_ekle(kok)
    satirlar = list(csv.DictReader(open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8")))
    kontrol("yeni gun eklendi", any(r["tarih"] == "2026-01-08" for r in satirlar))
    kontrol("satir sayisi 4", len(satirlar) == 4, len(satirlar))

    print("5) kaynak kesilirse arsiv korunur")
    os.remove(os.path.join(kok, "data/series/AAA.json"))
    arsiv.komut_ekle(kok)
    satirlar = list(csv.DictReader(open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8")))
    kontrol("kaynak gidince satirlar duruyor", len(satirlar) == 4, len(satirlar))

    print("6) okuma aninda duzeltme; arsiv ham kalir")
    with open(os.path.join(kok, "data/kurumsal_islem.csv"), "a", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(["AAA", "2026-01-07", 0.5, -50.0, "2026-01-07", "test"])
    ham = ortak.fiyat_oku(kok, "AAA", duzeltilmis=False)
    duz = ortak.fiyat_oku(kok, "AAA", duzeltilmis=True)
    kontrol("islem oncesi 0.5 ile carpildi", abs(duz["closes"][0] - ham["closes"][0] * 0.5) < 1e-9,
            (ham["closes"][0], duz["closes"][0]))
    kontrol("islem gunu degismedi", duz["closes"][2] == ham["closes"][2])
    kontrol("son gun degismedi", duz["closes"][-1] == ham["closes"][-1])
    disk = [r for r in csv.DictReader(open(os.path.join(kok, "data/fiyat.csv"), encoding="utf-8"))
            if r["tarih"] == "2026-01-05"][0]
    kontrol("DISKTEKI fiyat ham kaldi", float(disk["k"]) == 10.0, disk["k"])

    print("7) bozuk baslik yakalanir")
    with open(os.path.join(kok, "data/kurumsal_islem.csv"), "w", newline="", encoding="utf-8") as fh:
        fh.write("AAA,2026-01-07,0.5,-50,x,y\n")
    try:
        ortak.fiyat_oku(kok, "AAA")
        kontrol("bozuk baslik hata veriyor", False)
    except ValueError:
        kontrol("bozuk baslik hata veriyor", True)

    print("8) saglik raporu kapsam dususunu yakalar")
    s = json.load(open(os.path.join(kok, "data/arsiv_saglik.json"), encoding="utf-8"))
    kontrol("saglik: kapsam 1", s["kapsam"] == 1, s["kapsam"])
    kontrol("saglik: ozetSha var", bool(s.get("ozetSha")))
    sahte = {"toplamSatir": 99, "hisseler": {"AAA": {}, "BBB": {}}}
    s2 = arsiv.saglik(kok, arsiv.arsiv_oku(kok), sahte)
    kontrol("dusen hisse uyarisi", any("DUSEN" in u for u in s2["uyarilar"]), s2["uyarilar"])
    kontrol("satir dususu uyarisi", any("DUSTU" in u for u in s2["uyarilar"]), s2["uyarilar"])
finally:
    shutil.rmtree(kok, ignore_errors=True)

print()
if hata:
    print("BASARISIZ: " + ", ".join(hata))
    sys.exit(1)
print("TUM ARSIV TESTLERI GECTI")
