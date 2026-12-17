---
trigger: always_on
---

# Default Prompt Optimizer Routing

當使用者要求「優化這段 prompt」、「幫我優化 prompt / 提示詞」、「改寫這段 prompt / 提示詞」、「把這個需求寫得更好」或類似的 prompt 優化請求時，**必須先載入並嚴格執行 `ambitious-prompt` skill**（Felix Rieseberg 的 Altitude / Depth / Range / Outside Judge / Environment 框架）。

- 例外：僅當使用者明確要求「只要修錯字 / 翻譯 / 簡單潤稿，不用改架構」時，才跳過該 skill。
