---
format: cheatsheet-v2
---

# 闸灯规则

## A · 通行记录

### A1 · 判断能否推出

#### A1-01 蕴含与逆否

> - 蕴含（implication）$R\Rightarrow L$ 只排除红证且灯灭这一种记录。灯亮不能反推证件颜色。
> - 逆否命题（contrapositive）$\neg L\Rightarrow\neg R$ 与原命题等价。

##### A1-01e1 Pass colour

Every visitor with a red pass has a lit lamp. A visitor has a lit lamp. Must the pass be red?

###### 解答

No. A blue pass with a lit lamp satisfies the rule.

- 方法：A1-m1
- 题源：gate-1@1

##### A1-01e2 Lamp off

Every red pass lights the lamp. The lamp is off. Can the pass be red?

- 题源：gate-2@1

##### A1-m1 检验一条记录

> - 把待检验的断言取反，再找同时满足所有已知条件的记录。找到一条就足以否定该断言。

## B · 全部记录

### B1 · 检验全称命题

#### B1-01 反例

> - 全称命题（universal statement）要求每条记录成立。反例（counterexample）只需一条。

##### B1-01e1 One record

Can a single record disprove a rule that must hold for every visitor?

###### 解答

Yes. One violation falsifies a universal rule.

- 题源：audit-1@2

## 综合题

### Q-e1 Inspection

Every red pass must light the lamp. A log contains a red pass with its lamp off and a blue pass with its lamp on. Is the rule satisfied? Identify a witness.

#### 解答

No. The red pass with its lamp off violates the rule.

- 主知识点：A1-01
- 关联：B1-01
- 方法：A1-m1
- 题源：gate-3@1
