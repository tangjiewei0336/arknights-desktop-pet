# `pickup` 拾取

角色走向自己掉落的文件包或板夹，弯腰伸手，把它重新拿起来。脚本会等到角色真正拿起物品才继续。

## 语法 { #syntax }

```python
pickup(actor="self")
```

参数都要写出名称，也可以全部省略。角色名的含义见[角色绑定](../format.md#roles)。

## 参数 { #parameters }

| 字段 | 类型 | 默认值 | 要求 |
| --- | --- | --- | --- |
| `actor` | 角色名 | `"self"` | 拿回自己掉落物的角色。 |

## 启动要求 { #requirements }

角色可见且处于行走模式，已有一个属于自己的掉落物。物品由执行器从角色的掉落记录中定位。

## 完成与中断 { #completion }

角色抓住并举起物品后，动作完成。如果物品在此之前被移走，或鼠标接管角色，动作会中断。可先用 [`has_fallen_item`](../conditions.md#has_fallen_item) 检查是否有掉落物。

## 示例 { #example }

```python
pickup()
```

[判断能否开始](../conditions.md#can_start) · [按条件执行](../flow.md#if)
