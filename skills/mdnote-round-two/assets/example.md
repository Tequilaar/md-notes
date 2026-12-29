---
format: cheatsheet-v2
---

# 抽取标牌

## A · 限定范围

### A1 · 求条件比例

#### A1-01 等可能与条件概率

> - 每张标牌被抽到的机会相同。已知事件 $B$ 发生时，条件概率（conditional probability）只在满足 $B$ 的标牌中计算。
> - 在等可能抽样下，$P(A\mid B)=n(A\cap B)/n(B)$，要求 $n(B)>0$。两个方向的分母见[查阅表](#APP-a1)。

##### A1-01e1 Copper tray

A tray holds three round tags and two square tags. One tag is picked uniformly at random. What is the probability that it is round?

###### 解答

Three of the five tags are round, so the probability is $3/5$.

- 方法：A1-m1
- 题源：tray-1@1

##### A1-01e2 Stamped tags

Four of ten tags are stamped. A tag is drawn uniformly at random. Given that it is stamped, what is the probability that it is square if exactly one stamped tag is square?

- 题源：tray-2@1

##### A1-m1 圈定分母

> - 圈出题干中已知满足的条件。在圈内数符合所求性质的标牌，再除以圈内总数。反向提问时重新圈选。

## B · 合并计数

### B1 · 汇总多个托盘

#### B1-01 互斥分组

> - 互斥分组（disjoint groups）之间没有共同元素。每张标牌只在一个托盘里，分组计数之和等于总数。

## 综合题

### Q-e1 Mixed trays

Tray X holds three round and two square tags. Tray Y holds one round and six square tags. One tag is chosen uniformly from all twelve tags. Given that it is round, what is the probability it came from X?

#### 解答

Four tags are round. Three are from X, so the probability is $3/4$.

- 主知识点：A1-01
- 关联：B1-01
- 方法：A1-m1
- 题源：tray-3@1

## 附录

### APP-a1 查阅表

> - $X$ 表示来自托盘 X，$R$ 表示圆形。各行只在分母非零时使用。
>
>   | Given | Probability | Denominator |
>   | --- | --- | --- |
>   | Round | $P(X\mid R)$ | $n(R)$ |
>   | Tray X | $P(R\mid X)$ | $n(X)$ |
