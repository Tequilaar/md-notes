---
format: cheatsheet-v2
---

# 灯带手册

## A · 直线

### A1 · 求终点

#### A1-01 有向位移

> - 位移（displacement）有方向。规定向右为正，起点为 $s$，一次移动后位置是 $s+d$。
> - 相反方向的位移可以抵消。符号见[方向表](#APP-a1)。

##### A1-01e1 One move

Start at 3 and move two places left. Where do you stop?

###### 解答

$3-2=1$.

- 方法：A1-m1

##### A1-01e2 Missing start

A move of $-4$ ends at 6. Find the starting position.

##### A1-m1 统一正方向

> - 先约定向右为正，再按各次移动的方向写出带符号的位移。
> - 把这些位移相加后再加起点，得到未折返的位置。

#### A1-02 往返

> - 原路返回（return trip）时，总位移为零。走过的路程可以大于零。

##### A1-02e1 Round trip

Move five places right and five left. Find the total displacement.

###### 解答

$5-5=0$.

- 方法：A1-m1

## B · 圆环

### B1 · 求灯号

#### B1-01 周期编号

> - 圆环有 $n$ 盏灯，$n$ 为正整数，灯号为 $0$ 到 $n-1$。
> - 位置 $x$ 对应唯一的余数（remainder）$r$，满足 $x=kn+r$，$0\le r<n$，$k$ 为整数。

##### B1-01e1 Wrap around

Start at 6 on an eight-light ring. Move three places right. Find the final label.

###### 解答

$(6+3)\bmod 8=1$.

- 方法：A1-m1

## 综合题

### Q-e1 Two moves

On a ring labelled 0 through 7, start at 1. Move five places left and two right. Give the signed displacement and final label.

#### 解答

$-5+2=-3$. The final label is $(-2)\bmod 8=6$.

- 主知识点：A1-01
- 关联：B1-01
- 方法：A1-m1
- 题源：demo-7@1

### Q-e2 Return

On a ring labelled 0 through 6, start at 2. Move nine places right and retrace the same path. Give the total displacement and final label.

- 主知识点：A1-02
- 关联：B1-01

## 附录

### APP-a1 方向表

> - 这里的正方向沿灯带向右，移动量取正整数。
>
>   | Direction | 位移 |
>   | --- | ---: |
>   | Right | $+d$ |
>   | Left | $-d$ |

### APP-a2 小灯环

> - 四灯环的灯号按 $0,1,2,3$ 周期重复。
