# Terminal Bölme Yerleşimi — Kullanım Notu

## Yeni terminal eklerken

**+ Terminal** veya **+ Ajan** menü düğmelerine tıklayınca yeni bölme dengeli ızgaraya eklenir (`fromLegacy`). 2 bölme → yan yana, 3 bölme → sol boydan / sağda ikili sütun, 4+ → satır satır ızgara. Bölmeler eşit alan alır; eski "sağa küçülerek gitme" sorunu giderildi.

## Explicit (elle) bölme

Bölme başlığındaki **Sağa böl** / **Alta böl** düğmeleri, o bölmeyi tam olarak o yönde ikiye böler ve yalnızca o bölmenin payını etkiler.

## Ayırıcı sürükle

İki bölme arasındaki **ayırıcıya** tıklayıp sürükle → serbest boyutlandırma.  
Ayırıcıya odaklanıp **← → ↑ ↓** ok tuşlarıyla da ayarlanır.  
Ayırıcıya **çift tıkla** → o bölmenin çocukları eşitlenir.

## Bölme taşı / yer değiştir

Bölme başlığından **sürükle**, hedef bölmenin üzerine bırak:  
- **Ortaya** bırak → iki bölme yer değiştirir (xterm yeniden kurmaz).  
- **Kenara** bırak → kaynak oradan çıkar, hedefin o tarafına girer.  
- **Esc** → iptal.

## Hazır yerleşimler

2+ bölme açıkken sağ üst köşede **ızgara simgesi** düğme belirir.  
Tıkla ve seç:

| Seçenek | Sonuç |
|---------|-------|
| Eşit ızgara | `fromLegacy` dengeli ızgara (varsayılan ekleme davranışı ile aynı) |
| Yan yana | Tüm bölmeler tek row split, eşit pay |
| Alt alta | Tüm bölmeler tek column split, eşit pay |
| Odak (biri büyük) | İlk bölme ~2/3, geri kalanlar sütun halinde 1/3 |

Hazır yerleşim, bölmeleri kapatıp açmaz; yalnızca ağacı yeniden kurar.
