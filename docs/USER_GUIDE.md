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

## 3. आठ screens

| Screen | क्या मिलता है |
|---|---|
| Home | सारे markets, आज price कितना चल सकता है और अब तक कितना चल चुका है, alerts, position size |
| Chart | Candles, lines, structure और Replay (पुराना समय एक-एक candle चलाकर देखो) |
| Order flow | कौन ख़रीद रहा है, कौन बेच रहा है, बड़े orders कहाँ हैं |
| Setups | मौका है या नहीं, और 16 safety checks |
| Paper trading | नकली पैसे की trades, नतीजे, journal |
| Research | कोई idea असली पुराने data पर, costs काटकर, सच में चलता है या नहीं |
| Records | तुम्हारे असली trades और investments की diary |
| Settings | Limits, Claude, MT5, theme, और सब कुछ ठीक चल रहा है या नहीं |

## 4. रोज़ का एक काम

Live market पर paper trade से पहले किसी भी economic calendar में बड़ी news देखो, उसे Home पर **News** में डालो, फिर **I checked today's calendar** दबाओ। जब तक यह नहीं करोगे, नई live paper trade नहीं खुलेगी।

## 5. Claude से जोड़ना (free)

1. Claude Desktop install करके एक बार खोलो।
2. MarketMind में **Settings → Connections → Connect Claude Desktop** दबाओ।
3. Claude को पूरा बंद करके फिर खोलो। MarketMind चलती रहनी चाहिए।
4. Claude से पूछो: "मेरा gold setup BLOCKED क्यों है?" या "मेरी paper trades देखो, मैं क्या गलती कर रहा हूँ?"

Claude सिर्फ़ पढ़ सकता है। वह trade नहीं कर सकता और कुछ बदल नहीं सकता। जो वह पढ़ता है, वह Claude को वैसे ही जाता है जैसे तुम्हारा कोई भी message।

## 6. अपने broker का gold price (MT5)

**Settings → Connections** में account number, server, gold का symbol और **investor password** डालो। Main password कभी मत डालो। Trade कर सकने वाला password डालोगे तो app उसे मना कर देगी। MetaTrader 5 उसी computer पर install होना चाहिए।

## 7. Research कैसे करें

1. **Research** में Gold के सामने **Download** दबाओ (करीब आधा मिनट)।
2. Idea और candles चुनो, फिर **Run the test**। सब एक साथ देखने के लिए **Run every test** दबाओ (करीब आधा मिनट)।
3. नतीजा तीन में से एक होता है: **Passed**, **Not proven** या **Too few trades to know**।

**All tests side by side** में हर idea हर market पर दिखता है। जो idea सिर्फ़ एक खाने में अच्छा दिखे और बाकी में नहीं, वह शायद किस्मत है।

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
- ELIGIBLE का मतलब "safety checks पास", "जीत पक्की" नहीं।
- OKX का gold तुम्हारे broker के XAUUSD से अलग market है। Prices पास-पास चलते हैं, बराबर नहीं होते।
- यह financial सलाह नहीं है।
