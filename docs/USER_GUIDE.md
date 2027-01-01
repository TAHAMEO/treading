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

## 3. 14 screens, चार हिस्सों में

| हिस्सा | Screen | क्या मिलता है |
|---|---|---|
| **Look** | Home | चार सवालों के जवाब एक नज़र में: कुछ करना है? बड़ी news पास है? Price कहाँ जा सकता है? आज और कितना गँवा सकते हो? |
| | Chart | Live candles, trade कहाँ लेनी है (entry, stop, कहाँ बंद होगी), कोई भी indicator, और Replay |
| | **News** | App खुद calendar और headlines पढ़ती है: अगली बड़ी news कब, gold आमतौर पर कितना हिलता है, और हर headline अच्छी है या बुरी और क्यों |
| | **Prediction** | अगले 1, 4 और 24 घंटे में price किस range में रह सकता है, और वह अंदाज़ा पहले कितनी बार सही निकला |
| | Indicators | 9 timeframes एक साथ, और 40 indicators में से हर एक का नतीजा |
| | Order flow | कौन ख़रीद रहा है, कौन बेच रहा है, बड़े orders कहाँ हैं |
| **Trade on paper** | Setups | मौका है या नहीं, और 19 safety checks |
| | Paper trading | नकली पैसे की trades, कौन सा idea कमा रहा है, journal |
| | **Risk** | कितना stake पर है, एक बुरा दिन कितना ले सकता है, position size, और हर idea को बचने के लिए कितनी जीत चाहिए |
| **Learn** | Research | हर idea सालों के data पर, और 90% जीत की असली क़ीमत |
| | **My trades** | Exness, MT5 या Binance की अपनी file लाओ: app बताएगी कौन सी आदत सबसे ज़्यादा पैसा खा रही है |
| | Records | तुम्हारी diary |
| **App** | **Connections** | Claude, Exness / MT5 और Binance, तीनों यहाँ |
| | Settings | Limits, कौन सा idea चले, gold का खर्च, theme |

### Trade plan कैसे पढ़ें

1. **Chart** खोलो और ऊपर **1h, 2h, 3h या 4h** चुनो। हर timeframe के पास तीर है: price अपने average से ऊपर है या नीचे।
2. दाईं तरफ़ idea चुनो। शुरुआत **Smart breakout** से करो।
3. लाल डिब्बा = जितना risk है। हरा डिब्बा = जहाँ मुनाफ़ा लिया जाएगा। Smart breakout वहाँ आधी trade बंद करता है (**Take half**), stop entry पर लाता है, और बाकी आधी price के साथ चलती है। High win rate वहाँ पूरी trade बंद करता है।
4. **Buy above / Sell below**: candle इस price के पार **बंद** हो, तभी बात बनती है।
5. **Score**: app हर breakout को करीब 3,80,000 पुराने breakouts से मिलाकर number देती है। **62% से कम** हो तो trade नहीं लेती। नीचे कारण भी लिखे होते हैं।
6. **Trade it on paper by itself** चालू करोगे तो app नकली पैसे से खुद trade लेगी। Bitcoin और Ether के लिए Settings में **Crypto paper trading** भी चालू करो।

**Gold के लिए ज़रूरी:** OKX की fees पर ideas gold में कुछ नहीं कमा पाए। Broker का खर्च कम होता है। **Settings → Gold costs → Gold broker** चुनो, तभी app gold में खुद paper trade लेगी।

### Indicators screen कैसे पढ़ें

1. ऊपर की table बताती है कि इस वक्त 5 मिनट से 1 दिन तक हर timeframe क्या कह रहा है।
2. नीचे की रंगीन table में हर खाना एक indicator + एक timeframe है। **नीला = कमाया, नारंगी = गँवाया।** रंग जितना गहरा, असर उतना बड़ा। **✓** = साफ़ आगे, **?** = किस्मत भी हो सकती है।
3. किसी भी खाने को दबाओ: दाईं तरफ़ समझाया होता है कि वह indicator क्या है, आख़िरी signal क्या था, और नतीजा क्या रहा।
4. **Show it on the chart** दबाओ: उसकी lines और उसकी पुरानी trades live chart पर दिखेंगी।

**सच बात:** 95 लाख test trades में gold पर कोई भी अकेला indicator साफ़ फ़ायदे में नहीं निकला। छोटी candles (5m, 10m) पर सबसे ज़्यादा नुकसान है, क्योंकि खर्च छोटे stop को खा जाता है।

### तीनों ideas का सच

| | Smart breakout | High win rate | Trend follow |
|---|---|---|---|
| जीती | 66% | **72%** | 35% |
| बराबरी के लिए कितनी जीत चाहिए | 60% | 69% | 29% |
| एक trade का औसत | **+0.08 R** | +0.05 R | +0.13 R |
| लगातार सबसे ज़्यादा हार | 6 | 6 | 17 (सिर्फ़ gold पर 18) |
| सिर्फ़ gold पर साबित? | हाँ, थोड़े से | नहीं | नहीं |

**70, 80 या 90% जीत?** 72% मिल गया, वही **High win rate** है। 80% पर मुनाफ़ा साबित नहीं हुआ, और 89% पर औसत trade **घाटे में** थी: हर जीत इतनी छोटी हो जाती है कि एक हार सब खा जाती है। **Research → Why not 90% wins?** में पूरी table है।

ये नतीजे उन सालों के हैं जो score ने सीखते वक्त नहीं देखे थे। 12 नए markets पर High win rate पक्का साबित नहीं हुआ। करीब हर 10 में से 1 साल घाटे का हो सकता है। **Squeeze breakout** और **Sweep and return** फिर से जाँचे, फिर भी घाटे में रहे; वे सिर्फ़ सीखने के लिए हैं। इसलिए अभी सिर्फ़ paper पर चलाओ।

## 4. News और Prediction

**News अब app खुद पढ़ती है।** हर हफ्ते का economic calendar अपने-आप आता है, और बड़ी US news से 30 मिनट पहले और बाद नई paper trade नहीं खुलती। अगर calendar न आ सके तो app बताएगी; तब खुद calendar देखकर **I checked today's calendar** दबाओ।

- Headlines **आज** को समझाती हैं (70% दिनों में सही), **कल** को नहीं (55%)। इसलिए वे कभी score नहीं बदलतीं।
- Prediction में **range** पर भरोसा कर सकते हो: 80% वाली range सच में करीब 80% बार टिकी। **दिशा** करीब सिक्का उछालने जैसी है (51 से 54%), अकेले उस पर trade मत लो।

## 5. Claude से जोड़ना (free)

1. Claude Desktop install करके एक बार खोलो।
2. MarketMind में **Connections → Connect Claude Desktop** दबाओ।
3. Claude को पूरा बंद करके फिर खोलो।
4. Claude से बोलो: **"connect"**। MarketMind बंद हो तो Claude उसे खुद खोल देगा।
5. फिर पूछो: "मुझे morning brief दो", "मेरा gold setup BLOCKED क्यों है?", "मेरी trades देखो, कौन सी आदत महँगी पड़ रही है?" या "आज कितना risk बाकी है?"

यह उसी computer के Claude में चलता है जिस पर MarketMind है। Claude app खोल सकता है और पढ़ सकता है। वह trade नहीं कर सकता और कुछ बदल नहीं सकता। जो वह पढ़ता है, वह Claude को वैसे ही जाता है जैसे तुम्हारा कोई भी message।

## 6. Exness, MT5 और Binance

**Exness (या कोई भी MT5 broker):**

1. Exness वाला MetaTrader 5 इसी computer पर install करो और एक बार login करो।
2. MT5 में **Tools → Options → Server → Change** से **investor password** बनाओ। वह सिर्फ़ देख सकता है।
3. MarketMind में **Connections** खोलो, account number, server (जैसे Exness-MT5Real8) और investor password डालो। Gold का नाम (XAUUSDm) app खुद ढूँढ लेती है।

Main password कभी मत डालो। Trade कर सकने वाला password app मना कर देगी।

**Binance:** prices बिना key के ही दिखते हैं। अपना account देखना हो तो Binance पर ऐसी API key बनाओ जिसमें **सिर्फ़ Enable Reading** चालू हो, और उसे **Connections** में डालो। जो key trade या withdraw कर सकती है, app उसे मना कर देती है।

**बिना जोड़े भी:** Exness, MT5 या Binance से trades की file download करो और **My trades** में डालो।

यह हिस्सा असली Exness और Binance account के साथ अभी नहीं जाँचा गया, सिर्फ़ नकली जवाबों के साथ। पहली बार numbers अपने broker से मिलाकर देखो।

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
- दिन में 2% या हफ्ते में 5% गँवाने पर नई paper trades रुक जाती हैं।
- Account अपने सबसे ऊँचे स्तर से 10% गिर जाए तो नई trades रुक जाती हैं। पहले देखो क्या गड़बड़ हुई, फिर Settings में **Start again** दबाओ।
- ELIGIBLE का मतलब "safety checks पास", "जीत पक्की" नहीं।
- OKX का gold तुम्हारे broker के XAUUSD से अलग market है। Prices पास-पास चलते हैं, बराबर नहीं होते।
- यह financial सलाह नहीं है।
