# MarketMind: पूरी report

29 दिसंबर 2026, version 1.0.0

> **नया:** यह report version 1.0.0 की है। Version 1.1 की पूरी जाँच अंग्रेज़ी में [REPORT_EN.md](REPORT_EN.md) में है। सबसे ज़रूरी बात: 1 घंटे वाला gold का Squeeze breakout, जो यहाँ अच्छा दिख रहा था, पुराने gold data पर दोबारा जाँचने पर **नहीं टिका** (309 trades, औसत −0.11 R)।

## 1. सीधी बात

- App बन गई है और चलती है। `MarketMind.bat` एक ही file है। उसे double-click करो, वह सब install करके app खोल देती है।
- यह file एक साफ़ Windows computer (GitHub का) पर दो बार चलाई गई: पहली बार करीब आधे मिनट में खुली, दूसरी बार 6 सेकंड में। तुम्हारे अपने PC पर internet के हिसाब से ज़्यादा समय लग सकता है।
- सब कुछ free है। कोई account, API key या subscription नहीं चाहिए।
- **दोनों trading ideas में से कोई भी अभी पैसा कमाने वाला साबित नहीं हुआ।** App यह हर setup पर लिखती है। इसे सीखने, देखने और paper trading के लिए इस्तेमाल करो, असली पैसे के signal की तरह नहीं।
- App असली order कहीं नहीं भेज सकती। वह code इसमें है ही नहीं, और एक जाँच हर बार देखती है कि कोई जोड़ न दे।

## 2. क्या-क्या बना

| Screen | काम |
|---|---|
| Home | सारे markets, आज price कितना चल सकता है, alerts, news, position size |
| Chart | Candles, bands, structure, zones, volume profile, Replay |
| Order flow | असली order book, heatmap, footprint, delta, open interest, funding, liquidations |
| Setups | Setup और 16 safety checks, हर एक का कारण आसान शब्दों में |
| Paper trading | नकली पैसे की trades, नतीजे, journal |
| Research | असली पुराने data पर idea की जाँच |
| Records | असली trades और investments की diary, paper से बिलकुल अलग |
| Settings | Limits, connections, health, help file |

तस्वीरें [images](images) folder में हैं।

![Home](images/home-dark.png)
![Chart](images/chart-dark.png)
![Order flow](images/flow-dark.png)
![Setups](images/setups-dark.png)
![Research](images/research-dark.png)

### मैंने अपनी तरफ़ से जो जोड़ा

- **असली gold order flow, free में।** तुम्हारी V1.2 report कहती थी कि gold के लिए यह free नहीं मिलता। Broker के XAUUSD के लिए यह आज भी सच है। पर OKX exchange पर gold का एक contract है जिसका order book, trades और liquidations खुले हैं। वह तुम्हारे broker के price के पास-पास चलता है, पर बिलकुल वही नहीं है। App उसे अलग market की तरह दिखाती है।
- **आज price कितना चल सकता है (range)।** यह दिशा नहीं बताता, सिर्फ़ दूरी।
- **Claude connection (MCP)।** Settings में एक button है। Claude app का data पढ़कर तुम्हें समझा सकता है। वह trade या बदलाव नहीं कर सकता।
- Practice market (बिना internet), Replay, price alerts, trade journal, volume profile, position size calculator, Excel के लिए export, पहली बार की guide, Simple/Expert view, Ctrl+K search, light और dark theme।

### जो जानबूझकर नहीं बनाया

AI से price की भविष्यवाणी। 2026 की studies में ऐसे models ने "कल का price आज जैसा" वाले सीधे अनुमान से थोड़ा ही या बिलकुल बेहतर नहीं किया। वह सुनने में अच्छा लगता, पर गुमराह करता।

## 3. Research के असली नतीजे

Data: OKX gold contract की 60,343 candles (15 मिनट वाली), 9 अप्रैल 2025 से 28 दिसंबर 2026। कोई candle गायब या टूटी नहीं मिली। हर नतीजा सिर्फ़ उस data पर है जो idea चुनते समय छिपा कर रखा गया था, और सारे costs काटकर।

R = एक trade में लिया गया risk। +0.10 R मतलब औसतन risk का दसवाँ हिस्सा कमाया।

| Idea | Candle | Costs | Trades | औसत | 95% दायरा | नतीजा |
|---|---|---|---|---|---|---|
| Squeeze breakout | 15m | Broker | 531 | −0.01 R | −0.12 से +0.11 | साबित नहीं |
| Squeeze breakout | 15m | OKX | 55 | +0.03 R | −0.35 से +0.42 | trades कम |
| Squeeze breakout | 1h | Broker | 84 | +0.34 R | −0.01 से +0.72 | trades कम |
| Squeeze breakout | 1h | OKX | 43 | +0.47 R | −0.20 से +1.12 | trades कम |
| Squeeze breakout | 4h | Broker | 39 | +0.34 R | −0.11 से +0.78 | trades कम |
| Squeeze breakout | 4h | OKX | 38 | +0.19 R | −0.22 से +0.63 | trades कम |
| Sweep and return | 15m | Broker | 655 | +0.04 R | −0.07 से +0.14 | साबित नहीं |
| Sweep and return | 15m | OKX | 68 | +0.02 R | −0.32 से +0.36 | trades कम |
| Sweep and return | 1h | Broker | 219 | −0.05 R | −0.19 से +0.11 | साबित नहीं |
| Sweep and return | 1h | OKX | 76 | −0.30 R | −0.56 से −0.06 | trades कम, घाटे में |
| Sweep and return | 4h | Broker | 48 | +0.07 R | −0.32 से +0.43 | trades कम |
| Sweep and return | 4h | OKX | 47 | +0.06 R | −0.40 से +0.48 | trades कम |

**इसका मतलब:** Squeeze breakout 1h पर अच्छा दिखता है, पर 84 trades कम हैं और उसका दायरा zero को छूता है। किस्मत को अलग करने वाला score 63% आया, जबकि 95% चाहिए। 12 tests में से एक-दो यूँ ही अच्छे दिख जाते हैं। इसे paper पर देखते रहो, अभी भरोसा मत करो।

"Broker" costs एक अंदाज़ा हैं (0.35 spread, 0.05 slippage)। तुम्हारे broker का spread इससे अलग हो सकता है, और candles OKX की हैं, broker की नहीं।

**Range का अनुमान काम करता है:** 507 दिनों पर इसकी गलती सीधे अनुमान से 12% कम रही। "Wide day" के अंदर 80% दिन रहे, जितने रहने चाहिए थे।

## 4. Quality

### जाँच कैसे हुई

एक command (`scripts/check.sh`, Windows पर `check.ps1`) सब कुछ चलाती है: Python tests, style, types, security, passwords की खोज, screens के tests, असली browser में हर screen (dark और light, तीन चौड़ाइयों पर, accessibility के साथ)।

पूरी जाँच लगातार पाँच बार साफ़ निकली। हर बार tests का क्रम अलग था:

| समय (UTC, 29 दिसंबर) | Seed | जाँचें | Python tests | Browser tests |
|---|---|---|---|---|
| 00:07 | 101 | 18 में से 18 ठीक | 319 | 24 |
| 00:08 | 202 | 18 में से 18 ठीक | 319 | 24 |
| 00:09 | 303 | 18 में से 18 ठीक | 319 | 24 |
| 00:11 | 404 | 18 में से 18 ठीक | 319 | 24 |
| 00:12 | 505 | 18 में से 18 ठीक | 319 | 24 |

इनके अलावा 24 screen unit tests। Python code का 93% हिस्सा tests से होकर गुज़रता है। Position size, safety gate, ledger, paper trades और order book में 100%।

### Money code की जाँच

Position size, safety gate, ledger, paper trades और order book के code में एक program ने जानबूझकर 1,483 छोटी गलतियाँ डालीं, एक-एक करके। सवाल यह था कि tests उन्हें पकड़ते हैं या नहीं।

| हिस्सा | डाली गई गलतियाँ | पकड़ी गईं |
|---|---|---|
| Position size और safety gate | 498 | 98% |
| Ledger | 467 | 94% |
| Order book | 142 | 93% |
| Paper trades | 376 | 93% |
| **कुल** | **1,483** | **95%** (लक्ष्य 85%) |

पहली बार में 89% पकड़ी गई थीं। उसके बाद मैंने हाथ से हिसाब लगाकर और tests जोड़े। जो 79 नहीं पकड़ी गईं, उनमें ज़्यादातर शब्दों या नामों के बदलाव हैं, हिसाब के नहीं। Screens पर numbers और समय लिखने वाले code में 97% पकड़ी गईं (लक्ष्य 60%)।

### बाकी जाँचें

| जाँच | नतीजा |
|---|---|
| App को लिखते समय 7 बार ज़बरदस्ती बंद किया | 3,080 entries में से न कोई खोई, न दो बार लिखी गई |
| साफ़ Windows पर `MarketMind.bat` | दोनों बार खुली, shortcut बना, Claude connection ने जवाब दिया |
| Windows पर Python tests | 315 पास। 3 जानबूझकर छोड़े गए: दो में computer का password store या Claude की settings बदल जातीं (उनके अलग tests हैं), और एक मान असल में सही था |
| असली OKX data पर Order flow screen | 60 frames हर सेकंड |
| सबसे धीमा click | 112 ms (लक्ष्य 200 ms) |
| Claude के आठों tools, चलती app पर | आठों ने जवाब दिया |

### मिली हुई गलतियाँ

बनाते समय 15 गलतियाँ मिलीं और पंद्रहों ठीक कीं: 4 गंभीर (S1), 6 बड़ी (S2), 5 छोटी (S3)। हर एक के लिए एक जाँच है, ताकि वह चुपचाप वापस न आए। पूरी सूची [bug_ledger.md](quality/bug_ledger.md) में है।

### जो quality prompt से कम रह गया

- आखिरी master prompt, `specs/`, UI mockup और `OWNER_DECISIONS.md` मुझे नहीं मिले। इसलिए R01–R23 की पूरी सूची, 21 evidence categories, SD-01 से SD-25 datasets और हल किए हुए उदाहरणों से मिलान **नहीं** हो सका। मैंने जो खुद तय किया वह [PLAN.md](plan/PLAN.md) के section 7 में है।
- Screens के अलग-अलग हिस्सों के unit tests 80% तक नहीं पहुँचते। उनकी जाँच असली browser वाले tests से होती है।
- pandera, pre-commit, Lighthouse और py-spy नहीं लगाए। उनके काम की ज़रूरी जाँचें ऊपर वाली command में दूसरे तरीके से हैं, सिवाय CPU profiling के।
- Tests के नाम `test_bug_<id>` नहीं हैं। Bug ledger में हर bug के आगे उसके test का नाम लिखा है।

## 5. क्या अब भी गलत हो सकता है, और कितना संभव है

| बात | संभावना | क्या करना |
|---|---|---|
| **MT5 असली account से कभी नहीं जुड़ा।** मेरे पास न MT5 था, न account। नकली MT5 से जाँचा है | बीच की | पहली बार जोड़ते समय price को अपने MT5 से मिलाओ |
| Windows "unknown publisher" की चेतावनी दे, या antivirus file रोके | ज़्यादा | file पर certificate नहीं है, क्योंकि वह paid होता है। More info → Run anyway |
| OKX तुम्हारे internet या देश में बंद हो | कम से बीच की | App "Not connected" लिखेगी। Practice market फिर भी चलेगा |
| OKX अपना data format बदल दे | कम, पर कभी न कभी | App पुराना data दिखाने के बजाय रुक जाएगी। Code बदलना पड़ेगा |
| Paper trading असली से बेहतर दिखे | ज़्यादा | असली market में बड़े order और तेज़ news पर price और बुरा मिलता है |
| App बंद करने से ठीक पहले खोली trade का stop उसी मिनट में लगा हो | कम | App उस एक मिनट का stop नहीं पकड़ सकती |
| कई दिन लगातार चलने पर कोई दिक्कत | कम | लंबी जाँच घंटों की हुई है, हफ़्तों की नहीं |
| कोई bug जो मुझे नहीं दिखा | हमेशा कुछ न कुछ | Settings → Health → Help file भेजो |

अभी S1, S2 या S3 स्तर की कोई जानी हुई गलती खुली नहीं है। इसका मतलब यह नहीं कि कोई गलती है ही नहीं।

## 6. तुम्हारे फ़ैसले

मैंने ये दोनों **बंद** रखे हैं, क्योंकि तुम्हारी checklist में ये तुम्हारे फ़ैसले थे। दोनों Settings में एक switch से चालू होते हैं।

1. **D22:** Bitcoin और Ether की paper trading। देखना अभी भी चलता है।
2. **D23:** Order book का data record करना। Disk पर जगह लेता है।

## 7. Sources

Market data: [OKX public API](https://www.okx.com/docs-v5/en/) और [CFTC Commitments of Traders](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm)। पढ़ी हुई studies और हर source की जाँच का हाल [RESEARCH.md](plan/RESEARCH.md) में है। इस्तेमाल हुए open-source हिस्से [LICENSES.md](../LICENSES.md) में हैं।

यह financial सलाह नहीं है।
