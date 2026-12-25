---
course: Test
format: cheatsheet-v1
---

# Test Sheet

开头的说明。先看 [D5](#D5)，再看 [D5-01](#D5-01)。

## A · 智能体

### A1 · 选 agent 类型

题干：performance measure。

#### 知识点

##### A1-01 五种类型
标签：待定

simple reflex 只看现在的感知。

## D · 逻辑

### D4 · 小论域展开

#### 题目

##### D4-e1 给一张表

第 1 句是真是假？

###### 解答

True。

### D5 · 英文句子写成 FOL

题干：formalize、every、some。

#### 知识点

##### D5-01 量词的否定
标签：必抄

看到「不是所有」，用这张表。

| 名称 | 公式 | 标签 |
|---|---|---|
| 否定 ∀ | $\neg\forall x\,P(x)\equiv\exists x\,\neg P(x)$ | |
| 否定 ∃ | $\neg\exists x\,P(x)\equiv\forall x\,\neg P(x)$ | 可删 |

#### 解答方法

##### D5-02 写成 FOL
标签：待定

先定外层是 ∀ 还是 ∃，再写里层。

#### 题目

##### D5-e1 学生和作业

不是所有学生都交了作业。

###### 解答

$\neg\forall x\,(S(x)\Rightarrow H(x))$

##### D5-e2 机器人

没有一个机器人完成了全部任务。

###### 解答

$\neg\exists x\,(R(x)\land\forall y\,(K(y)\Rightarrow C(x,y)))$

## E · 概率

### E1 · 联合表

#### 知识点

##### E1-01 边缘化
标签：待定

$P(X)=\sum_y P(X,y)$

#### 易错

##### E1-02 分母
标签：待定

忘了除以总和。
