# MarketMind: इस्तेमाल करने का तरीका

## 1. शुरू करना

1. `MarketMind.bat` पर double-click करो। (Windows 10 या 11, 64-bit)
2. Windows पूछे "क्या आप इस file को चलाना चाहते हैं?" तो **Run** दबाओ। नीला "Windows protected your PC" दिखे तो **More info**, फिर **Run anyway**।
3. पहली बार internet चाहिए और कुछ मिनट लगते हैं। App अपने हिस्से खुद download करती है।
4. App अपने-आप खुल जाती है। Desktop पर MarketMind का shortcut भी बन जाता है। अगली बार उसी से खोलो।

साथ में खुलने वाली काली window को खुला रहने दो। App उसी में चलती है। App बंद करनी हो तो वही window बंद करो।

## 2. पहला दिन

1. **Start with practice data** दबाओ। इसमें prices बनावटी हैं, इसलिए आराम से सीख सकते हो।
2. **Paper trading** में जाओ, Practice prices चुनो और **Add** दबाकर नकली पैसा डालो।
3. **Setups** में जाओ। Setup दिखे तो पढ़ो कि वह ELIGIBLE है या BLOCKED, और क्यों।
4. **Try your own idea** में अपना stop और target डालकर एक practice trade खोलो।
5. ऊपर market बदलकर **Gold perpetual (OKX)** चुनो। ये असली live prices हैं।

हर panel पर छोटा **?** है। उसे दबाओ तो वह panel आसान शब्दों में समझा देता है।

## 3. नौ screens

| Screen | क्या मिलता है |
|---|---|
| Home | सारे markets, अगला breakout कितना पास है, आज price कितना चल सकता है, alerts, position size |
| Chart | Live candles, trade कहाँ लेनी है (entry, stop, आधा कहाँ बंद होगा), पुरानी trades, कोई भी indicator, और Replay |
| **Indicators** | 9 timeframes एक साथ, और 20 indicators में से हर एक का नतीजा: कितने % जीता, कितना कमाया या गँवाया |
| Order flow | कौन ख़रीद रहा है, कौन बेच रहा है, बड़े orders कहाँ हैं |
| Setups | मौका है या नहीं, और 18 safety checks |
| Paper trading | नकली पैसे की trades, कौन सा idea कमा रहा है, journal |
| Research | हर idea सालों के data पर, costs काटकर; और एक अच्छा या बुरा साल कैसा दिख सकता है |
| Records | तुम्हारे असली trades और investments की diary |
| Settings | Limits, कौन सा idea चले, gold का खर्च, Claude, MT5, theme |

### Trade plan कैसे पढ़ें

1. **Chart** खोलो और ऊपर **1h, 2h, 3h या 4h** चुनो। हर timeframe के पास तीर है: price अपने average से ऊपर है या नीचे।
2. दाईं तरफ़ idea चुनो। शुरुआत **Smart breakout** से करो।
3. लाल डिब्बा = जितना risk है। हरा डिब्बा = जहाँ आधी trade मुनाफ़े में बंद होगी (**Take half**)। उसके बाद stop entry पर आ जाता है और बाकी आधी trade price के साथ चलती है।
4. **Buy above / Sell below**: candle इस price के पार **बंद** हो, तभी बात बनती है।
5. **Score**: app हर breakout को करीब 3,80,000 पुराने breakouts से मिलाकर number देती है। **62% से कम** हो तो trade नहीं लेती। नीचे कारण भी लिखे होते हैं।
6. **Trade it on paper by itself** चालू करोगे तो app नकली पैसे से खुद trade लेगी। Bitcoin और Ether के लिए Settings में **Crypto paper trading** भी चालू करो।

**Gold के लिए ज़रूरी:** OKX की fees पर दोनों ideas gold में घाटे में रहे। Broker का खर्च कम होता है। **Settings → Gold costs → Gold broker** चुनो, तभी app gold में खुद paper trade लेगी।

### Indicators screen कैसे पढ़ें

1. ऊपर की table बताती है कि इस वक्त 5 मिनट से 1 दिन तक हर timeframe क्या कह रहा है।
2. नीचे की रंगीन table में हर खाना एक indicator + एक timeframe है। **नीला = कमाया, नारंगी = गँवाया।** रंग जितना गहरा, असर उतना बड़ा। **✓** = साफ़ आगे, **?** = किस्मत भी हो सकती है।
3. किसी भी खाने को दबाओ: दाईं तरफ़ समझाया होता है कि वह indicator क्या है, आख़िरी signal क्या था, और नतीजा क्या रहा।
4. **Show it on the chart** दबाओ: उसकी lines और उसकी पुरानी trades live chart पर दिखेंगी।

**सच बात:** 45 लाख test trades में gold पर कोई भी अकेला indicator साफ़ फ़ायदे में नहीं निकला। छोटी candles (5m, 10m) पर सबसे ज़्यादा नुकसान है, क्योंकि खर्च छोटे stop को खा जाता है।

### दोनों ideas का सच

| | Smart breakout | Trend follow |
|---|---|---|
| जीती | 65% | 36% |
| औसत जीत / औसत हार | +0.56 R / −0.84 R | +1.52 R / −0.65 R |
| एक trade का औसत | +0.08 R | +0.12 R |
| लगातार सबसे ज़्यादा हार, सारे markets मिलाकर | 6 | 15 |
| सबसे खराब हिस्से में लगातार हार | 8 (सिर्फ़ Gold) | 16 (Bitcoin और Ether) |

ये नतीजे उन सालों के हैं जो score ने सीखते वक्त नहीं देखे थे। फिर भी सिर्फ़ gold पर फ़ायदा अभी पक्का साबित नहीं है, और करीब हर 8 में से 1 साल घाटे का हो सकता है। **Squeeze breakout** और **Sweep and return** सालों में घाटे में रहे; वे सिर्फ़ सीखने के लिए हैं। इसलिए अभी सिर्फ़ paper पर चलाओ।

## 4. रोज़ का एक काम

Live market पर paper trade से पहले किसी भी economic calendar में बड़ी news देखो, उसे Home पर **News** में डालो, फिर **I checked today's calendar** दबाओ। जब तक यह नहीं करोगे, नई live paper trade नहीं खुलेगी।

## 5. Claude से जोड़ना (free)

1. Claude Desktop install करके एक बार खोलो।
2. MarketMind में **Settings → Connections → Connect Claude Desktop** दबाओ।
3. Claude को पूरा बंद करके फिर खोलो।
4. Claude से बोलो: **"connect"**। MarketMind बंद हो तो Claude उसे खुद खोल देगा, फिर live prices बताएगा।
5. फिर पूछो: "gold में अगली trade कहाँ है?", "सारे timeframes क्या कह रहे हैं?", "RSI का नतीजा कैसा रहा?", "मेरा gold setup BLOCKED क्यों है?" या "मेरी paper trades देखो, मैं क्या गलती कर रहा हूँ?"

यह उसी computer के Claude में चलता है जिस पर MarketMind है। Phone या website वाला Claude तुम्हारे computer तक नहीं पहुँच सकता।

Claude app खोल सकता है और पढ़ सकता है। वह trade नहीं कर सकता और कुछ बदल नहीं सकता। जो वह पढ़ता है, वह Claude को वैसे ही जाता है जैसे तुम्हारा कोई भी message।

## 6. अपने broker का gold price (MT5)

**Settings → Connections** में account number, server, gold का symbol और **investor password** डालो। Main password कभी मत डालो। Trade कर सकने वाला password डालोगे तो app उसे मना कर देगी। MetaTrader 5 उसी computer पर install होना चाहिए।

## 7. Research कैसे करें

1. **Research** में Gold के सामने **Download** दबाओ (करीब आधा मिनट)।
2. Idea और candles चुनो, फिर **Run the test**। सब एक साथ देखने के लिए **Run every test** दबाओ (करीब 10 सेकंड)।
3. नतीजा तीन में से एक होता है: **Passed**, **Not proven** या **Too few trades to know**।

**All tests side by side** में हर idea हर market पर दिखता है। जो idea सिर्फ़ एक खाने में अच्छा दिखे और बाकी में नहीं, वह शायद किस्मत है।

**What could one year look like?** में risk बदलकर देखो कि बीच का, अच्छा और बुरा साल कैसा हो सकता है।

"1 R" मतलब एक trade में जितना risk लिया। +0.5 R मतलब risk का आधा कमाया।

## 8. कुछ गड़बड़ हो तो

- ऊपर लाल पट्टी दिखे तो उसमें कारण लिखा होता है।
- **Settings → Health** में देखो कि कौन सा हिस्सा नहीं चल रहा।
- **Help file** दबाओ। उसमें logs होते हैं, password या account number नहीं।
- App खुले ही नहीं तो काली window की आख़िरी lines पढ़ो।

## 9. तुम्हारा data कहाँ है

सब कुछ तुम्हारे computer पर `%LOCALAPPDATA%\MarketMind\data` में है। Backup के लिए app बंद करके यह folder copy कर लो। App हटानी हो तो `%LOCALAPPDATA%\MarketMind` folder और desktop का shortcut delete कर दो।

## 10. याद रखो

- App असली order कहीं नहीं भेज सकती।
- Account अपने सबसे ऊँचे स्तर से 10% गिर जाए तो नई trades रुक जाती हैं। पहले देखो क्या गड़बड़ हुई, फिर Settings में **Start again** दबाओ।
- ELIGIBLE का मतलब "safety checks पास", "जीत पक्की" नहीं।
- OKX का gold तुम्हारे broker के XAUUSD से अलग market है। Prices पास-पास चलते हैं, बराबर नहीं होते।
- यह financial सलाह नहीं है।
