---
format: cheatsheet-v2
---

# 样盒抽取

## A · 已知条件

### A1 · 计算条件比例

#### A1-01 条件概率

> - 条件概率（bedingte Wahrscheinlichkeit）在等可能抽样下，以满足条件的球数为分母。条件集合必须非空。
>
>   | 条件 | 比例 |
>   | --- | --- |
>   | 已知盒子 $K$ | $P(R\mid K)=n(R\cap K)/n(K)$ |
>   | 已知颜色 $R$ | $P(K\mid R)=n(K\cap R)/n(R)$ |
>
> - 计数见[样盒表](#APP-a1)。

##### A1-01e1 Kiste K

In K liegen drei rote und eine blaue Kugel. Wie groß ist der Rotanteil in K?

###### 解答

Der Rotanteil beträgt $3/4$.

- 题源：box-1@1

##### A1-01e2 Kiste L

In L liegen zwei rote und drei blaue Kugeln. Wie groß ist der Blauanteil in L?

- 题源：box-2@1

#### A1-02 补事件

> - 同一条件下，补事件（Gegenereignis）与原事件的概率之和为一。

##### A1-02e1 Kiste M

In M beträgt der Rotanteil die Hälfte. Wie groß ist der Anteil der übrigen Farbe?

###### 解答

Der übrige Anteil beträgt $1-1/2=1/2$.

- 题源：rest-1@2

## B · 汇总

### B1 · 合并互斥计数

#### B1-01 按盒求总数

> - 每个球只在一个盒子内。某一颜色的总数（Gesamtzahl）等于各盒该颜色的球数之和。

## 综合题

### Q-e1 Herkunft

Aus allen zwölf Kugeln wird eine gleichverteilt gezogen. Die Kugel ist rot. Wie wahrscheinlich ist es, dass sie aus K stammt? Die vier Kisten K, L, M und N enthalten drei, zwei, eine bzw. keine rote Kugel.

#### 解答

Drei von sechs roten Kugeln liegen in K. Die Wahrscheinlichkeit beträgt $3/6=1/2$.

- 主知识点：A1-01
- 关联：B1-01
- 题源：box-3@1

## 附录

### APP-a1 样盒表

> - $R$ 表示红球，$X$ 表示所在盒。各行比例以本行总数为分母。
>
>   | Kiste | Rot | Blau | Gesamt | $P(R\mid X)$ |
>   | --- | ---: | ---: | ---: | ---: |
>   | K | 3 | 1 | 4 | $3/4$ |
>   | L | 2 | 3 | 5 | $2/5$ |
>   | M | 1 | 1 | 2 | $1/2$ |
>   | N | 0 | 1 | 1 | $0$ |
>   | Alle | 6 | 6 | 12 | $1/2$ |
