---
format: cheatsheet-v1
note: 测试用：分栏打印时一栏里放不下的东西。长公式、折不开的公式、八列的表格、长长的一个词、缩进的例题框。
---

# 宽的东西

## W · 分栏时放不下的

### W-01 长公式，折得开
标签：必抄

这一条的公式很长，但是中间有等号和乘号，可以折成几行。

$$\int_{-\infty}^{\infty} e^{-x^2}\,dx=\sqrt{\pi}\qquad\text{以及}\qquad\mathbf{A}=\begin{pmatrix}a_{11}&a_{12}&a_{13}&a_{14}\\a_{21}&a_{22}&a_{23}&a_{24}\\a_{31}&a_{32}&a_{33}&a_{34}\end{pmatrix}\cdot\begin{pmatrix}x_1\\x_2\\x_3\\x_4\end{pmatrix}=\begin{pmatrix}b_1\\b_2\\b_3\end{pmatrix}$$

### W-02 一整块的公式，折不开
标签：待定

括号是一整块，中间折不开，两栏也放不下。

$$\left(\frac{a_1+a_2+a_3+a_4+a_5+a_6+a_7+a_8+a_9+a_{10}+a_{11}+a_{12}}{b_1+b_2+b_3}\right)^2$$

这一块两栏放得下，三栏放不下。

$$\left[\,x_1+x_2+x_3+x_4+x_5+x_6+x_7+x_8+x_9\,\right]$$

### W-03 八列的表格
标签：可删

| 名称 | 公式 | 条件 | 出处 | 备注 | 例子 | 反例 | 标签 |
|---|---|---|---|---|---|---|---|
| 规则甲 | $\neg\forall x\,(P(x)\Rightarrow Q(x))\equiv\exists x\,(P(x)\land\neg Q(x))$ | $x\in\mathbb{R}^{n}$ 且 $n\ge1$ | 第一讲 | 这一格的字比较多，要占不少地方 | $\sum_{k=0}^{n}\binom{n}{k}=2^n$ | 没有 | 待定 |
| 规则乙 | $\neg\exists x\,(P(x)\land Q(x))\equiv\forall x\,(P(x)\Rightarrow\neg Q(x))$ | $x\in\mathbb{R}^{n}$ 且 $n\ge2$ | 第二讲 | 这一格的字也不少，同样要占地方 | $\sum_{k=0}^{n}k\binom{n}{k}=n2^{n-1}$ | 没有 | |

### W-04 小表格和别的
标签：必抄

| 写法 | 意思 | 标签 |
|---|---|---|
| $\forall x$ | 对所有 | |
| $\exists x$ | 存在 | 待定 |

- 列表里的一条，下面跟着一行公式：

  $$a^2+b^2=c^2$$

- 很长的一个词：aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

```python
def a_function_with_a_very_long_name(first_argument, second_argument, third_argument, fourth_argument): return first_argument
```

#### W-04e1 例题：缩进的框里也一样

题目里也有一张八列的表格。

| 一 | 二 | 三 | 四 | 五 | 六 | 七 | 八 |
|---|---|---|---|---|---|---|---|
| $a_1+b_1=c_1$ | $a_2+b_2=c_2$ | $a_3+b_3=c_3$ | $a_4+b_4=c_4$ | $a_5+b_5=c_5$ | $a_6+b_6=c_6$ | $a_7+b_7=c_7$ | $a_8+b_8=c_8$ |

##### 解答

$$\left(\frac{a_1+a_2+a_3+a_4+a_5+a_6+a_7+a_8+a_9+a_{10}+a_{11}+a_{12}}{b_1+b_2+b_3}\right)^2$$
