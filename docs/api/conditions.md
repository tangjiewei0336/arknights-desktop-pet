# 判断条件

条件写在 [`if` 或 `elif`](flow.md#if) 中。条件只读取运行时的角色和桌面状态，返回真或假。

## `can_start` { #can_start }

检查一个具体动作当前能否开始。检查使用动作自身的参数、默认值和启动条件。需要根据当前动作是否可用来决定别的行为时，可用这个条件。只想尝试执行一次时，可直接写 [`attempt`](flow.md#attempt)。

| 参数 | 类型 | 要求 |
| --- | --- | --- |
| `action` | 动作调用 | 必填，作为位置参数。接受[动作索引](index.md#动作索引)中的六个动作。 |

```python
if can_start(high_five()):
    attempt(wave())
```

## `has_fallen_item` { #has_fallen_item }

指定角色可见，且有自己的文件包或板夹掉落在桌面时为真。拾取还需要角色处于行走模式。

| 参数 | 类型 | 默认值 | 要求 |
| --- | --- | --- | --- |
| `actor` | 角色名 | `"self"` | 可选，接受[角色绑定](format.md#roles)中的值。 |

```python
if has_fallen_item(actor="home"):
    attempt(pickup(actor="home"))
```

## `and` { #all }

从左到右求值，第一个假使结果为假，全部为真时结果为真。

```python
if not has_fallen_item() and can_start(high_five()):
    attempt(wave())
```

## `or` { #any }

从左到右求值，第一个真使结果为真，全部为假时结果为假。

```python
if can_start(carry()) or can_start(drag()):
    nod()
```

## `not` { #not }

将紧随其后的条件取反。括号可以用来明确组合顺序。

```python
if not (has_fallen_item() or can_start(high_five())):
    nod()
```

[控制流程](flow.md) · [可载入的互动示例](../examples/interaction.policy)
