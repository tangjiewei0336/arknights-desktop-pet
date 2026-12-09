# `pickup` 拾取

等待角色拿回自己掉落的文件包或板夹。角色可以继续走向物品，弯身伸手，再把物品拿起来。

## 语法 { #syntax }

```python
pickup(actor="self")
```

使用命名参数。所有参数均可省略，角色名见[角色绑定](../format.md#roles)。

## 参数 { #parameters }

| 字段 | 类型 | 默认值 | 要求 |
| --- | --- | --- | --- |
| `actor` | 角色名 | `"self"` | 拿回自己掉落物的角色。 |

## 启动要求 { #requirements }

角色可见且处于行走模式，已有一个属于自己的掉落物。物品由执行器从角色的掉落记录中定位。

## 完成与中断 { #completion }

物品已经被抓住并举起时完成。掉落记录在拾取成功前被清除，或鼠标接管相关角色时，策略中断。可用 [`has_fallen_item`](../conditions.md#has_fallen_item) 单独检查是否有掉落物。

## 示例 { #example }

```python
pickup()
```

[判断能否开始](../conditions.md#can_start) · [按条件执行](../flow.md#if)
