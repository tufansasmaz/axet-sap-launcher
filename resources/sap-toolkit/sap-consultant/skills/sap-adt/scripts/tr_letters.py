"""Turkish words written without their letters, in what the engine is about to write.

A text a user reads in SAP -- an object's description, a message, a text element, a
button, a title, a column heading, a text literal in ABAP -- is written with its own
letters: `Sözleşme`, never `Sozlesme`. The rule was prose in sap-adt's SKILL.md (Critical
Rule 4), an agent that never read that section folded the letters anyway, and consultants
found `Sozlesme No` on buttons, messages and column headings (2026-12-15). This module is
the rule as code; write_gate runs it before anything is sent.

A word is reported when it is one of the words below with its Turkish letters taken out
(`Sozlesme`, `SOZLESME`, `sozlesmesi`). The list is of words that exist in SAP texts and
whose folded spelling is no word of its own in Turkish or English; short or ambiguous
ones (`Tür`/`tur`, `Adı`/`adi`, `Boş`/`bos`, `Satış`/`satisfy`) are left out on purpose.
A false refusal costs a consultant a retry; a list that guesses costs trust in the gate.

Standard library only; nothing here talks to SAP.
"""
from __future__ import annotations

import re

# The correct spelling of each word. Its folded form is derived, never typed twice.
WORDS = (
    "Sözleşme", "Müşteri", "Sipariş", "Ödeme", "İşlem", "Satıcı", "Ürün", "Başlangıç",
    "Bitiş", "Açıklama", "Kayıt", "Güncelle", "Güncelleme", "Kaydet", "Çıkış", "Giriş",
    "Seçim", "Seçiniz", "Değer", "Değişiklik", "Değiştir", "Görüntüle", "Yazdır",
    "Gönder", "Gönderim", "Başarılı", "Başarıyla", "Uyarı", "Şirket", "Üretim",
    "Kullanıcı", "Oluştur", "Oluşturma", "Düzenle", "Göster", "İptal", "Yükle",
    "Yükleme", "Bulunamadı", "Lütfen", "Geçersiz", "Alanı", "Giriniz", "Tamamlandı",
    "İşlendi", "Çalıştır", "Açık", "Kapalı", "Dönem", "Borç", "İade", "İndirim",
    "Şube", "Araç", "Sürücü", "Çalışan", "Maaş", "Bölüm", "Müdür", "Onaylandı",
    "Reddedildi", "Gümrük", "Fatura", "Tedarikçi", "Talep", "Sayım", "Ölçü", "Birim",
    "Ağırlık", "Hacim", "Sevk", "Teslim", "Alıcı", "Gönderen", "Düzeltme", "Silindi",
    "Kaydedildi", "Güncellendi", "Oluşturuldu", "Değiştirildi", "Yetki", "Yetkiniz",
    "Aranan", "Seçilen", "Seçili", "Ödenen", "Ödendi", "Tahsilat", "Hesaplama",
    "Hesaplandı", "Kalem", "Başlık", "Özet", "Ayrıntı", "Detaylı", "Toplam", "Sıra",
    "Numarası", "Tarihi", "Tutarı", "Miktarı", "Fiyatı", "Durumu", "Açıklaması",
    "Eşleşme", "Eşleştir", "Karşılama", "İhtiyaç", "Ürünler", "Müşteriler",
)

_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def fold(word: str) -> str:
    """The word as it arrives when its Turkish letters are dropped, lower case."""
    return word.translate(_FOLD).lower()


def _lower_ascii(word: str) -> str:
    """Lower case without Python's dotted-i surprise: 'I' -> 'i', 'İ' stays non-ASCII."""
    return "".join(ch.lower() if ch.isascii() else ch for ch in word)


# folded stem -> correct spelling; only words that change when folded
_STEMS = {fold(w): w for w in WORDS if fold(w) != w.lower()}
# A stem matches the start of a word, so its suffixes are caught too (sozlesmesi,
# musteriler); the stem must be at least this long for that, so a short one only
# matches a whole word.
_PREFIX_MIN = 6
# A token with an underscore or a digit is a technical name (GV_SOZLESME, P_MUSTERI1),
# not a text; it is read whole and skipped.
_WORD = re.compile(r"[A-Za-z0-9_ÇĞİÖŞÜçğıöşü]+")


def findings(text: str) -> list[tuple[str, str]]:
    """[(word as written, correct spelling of its stem)] for each folded word in text."""
    out = []
    for m in _WORD.finditer(text or ""):
        word = m.group(0)
        if not word.isascii() or "_" in word or any(ch.isdigit() for ch in word):
            continue                     # it has its letters, or it is a name
        low = _lower_ascii(word)
        if low in _STEMS:
            out.append((word, _STEMS[low]))
            continue
        for stem, right in _STEMS.items():
            if len(stem) >= _PREFIX_MIN and low.startswith(stem):
                out.append((word, right + "…"))
                break
    return out


# ABAP text literals: '...' and `...` and the text parts of |...|. A literal with no
# lower-case letter is taken as a technical value ('ODEME' as a domain value) and left
# alone; a text a person reads has lower case in it.
_LITERAL = re.compile(r"'((?:[^']|'')*)'|`((?:[^`]|``)*)`|\|((?:[^|\\]|\\.)*)\|")


def source_findings(source: str) -> list[tuple[int, str, str]]:
    """[(line, word, correct)] for folded words inside ABAP text literals."""
    out = []
    for no, line in enumerate((source or "").splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("*"):
            continue                     # a full-line comment is not shown to a user
        code = line.split('"', 1)[0] if '"' in line and "'" not in line.split('"', 1)[0] \
            and "|" not in line.split('"', 1)[0] else line
        for m in _LITERAL.finditer(code):
            lit = next(g for g in m.groups() if g is not None)
            if lit == lit.upper():
                continue
            lit = re.sub(r"\{[^}]*\}", " ", lit)   # template expressions are code
            for word, right in findings(lit):
                out.append((no, word, right))
    return out


# Arguments that hold a text a user reads, in any WRITE tool, at any depth.
TEXT_KEYS = frozenset({
    "description", "title", "text", "short_label", "medium_label", "long_label",
    "heading_label", "label", "tooltip", "icon_text", "heading", "header", "short_text",
    "titlebar", "layout",
})


def argument_findings(bound: dict) -> list[tuple[str, str, str]]:
    """[(argument path, word, correct)] over every text argument of a tool call."""
    out = []

    def walk(value, path, is_text):
        if isinstance(value, str):
            if is_text:
                out.extend((path, w, r) for w, r in findings(value))
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, "%s.%s" % (path, k) if path else str(k), str(k).lower() in TEXT_KEYS)
        elif isinstance(value, (list, tuple)):
            for i, v in enumerate(value):
                walk(v, "%s[%d]" % (path, i), is_text)

    for key, value in (bound or {}).items():
        walk(value, key, key.lower() in TEXT_KEYS)
    return out
