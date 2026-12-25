---
course: Test
format: cheatsheet-v1
---

# Test Cheat Sheet

看到这一页先找模块，再找条目。

## L · Logic

### L-01 量词的否定
标签：必抄

看到「不是所有」「没有一个」，用这张表。

| 名称 | 公式 | 出处 | 标签 |
|---|---|---|---|
| 否定 ∀ | $\neg\forall x\,P(x)\equiv\exists x\,\neg P(x)$ | F(1) | |
| 否定 ∃ | $\neg\exists x\,P(x)\equiv\forall x\,\neg P(x)$ | F(2) | |
| 否定蕴含 | $\neg(A\Rightarrow B)\equiv A\land\neg B$ | D(2) | 可删 |

### L-02 把 ¬ 往里推
标签：待定

看到「不是所有」，先把 ¬ 写在最外面，再往里推。每个量词都要变。步骤：先翻量词，再拆蕴含，最后检查 ¬ 是不是**贴着谓词**，不能写在变量前面。

$$
\neg(A\Rightarrow B)\equiv A\land\neg B
$$

> 比例形式：$P(x)=\frac{a+b}{c}$，这一行有分数，$x_1^2$ 也在。

1. 第一步 $\neg\forall x$
2. 第二步，看 `code|x` 和 $KB\models\alpha$

#### L-02e1 不是所有学生都交了作业

写成 FOL，把 ¬ 推到最里面。

##### 解答

$\neg\forall x\,(S(x)\Rightarrow H(x))$
$\equiv\exists x\,(S(x)\land\neg H(x))$

#### L-02e2 没有一个机器人完成了全部任务

写成 FOL。

##### 解答

$\neg\exists x\,(R(x)\land\forall y\,(K(y)\Rightarrow C(x,y)))$

### L-03 画图的例子
标签：可删

```tikz
\node[draw,circle] (a) {$A_1$}; \node[draw,circle,right=of a] (b) {B}; \draw[-Stealth] (a)--(b) node[midway,above]{因果};
```

## P · Probability

### P-01 贝叶斯
标签：必抄

$P(A\mid B)=\frac{P(B\mid A)\,P(A)}{P(B)}$
