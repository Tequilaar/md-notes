---
format: cheatsheet-v2
---

# 抽取标牌

## A · 限定范围

### A1 · 求条件比例

#### A1-01 等可能与条件概率

已知事件 $B$ 发生时，条件概率（conditional probability）只在满足 $B$ 的标牌中计算。

$$
P(A\mid B)=\frac{n(A\cap B)}{n(B)}
$$

- 计数公式要求每张标牌被抽到的机会相同，且 $n(B)>0$。
- 判据是题目已经给定了哪个条件。互换条件和所求事件，分母通常会变，见[查阅表](#APP-a1)。
- 反例是每张标牌被抽到的概率不同。这时只数张数可能出错，应改用 $P(A\cap B)/P(B)$，其中 $P(B)>0$。

## 附录

### APP-a1 查阅表

$X$ 表示来自托盘 X，$R$ 表示圆形。下表适用于等可能抽取且分母非零的情形。

| Given | Probability | Denominator |
| --- | --- | --- |
| Round | $P(X\mid R)$ | $n(R)$ |
| Tray X | $P(R\mid X)$ | $n(X)$ |
