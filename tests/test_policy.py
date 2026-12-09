import unittest

from deskpet.animation.policy import ActionReceipt, PolicyRunner, validate_policy


class PolicyTest(unittest.TestCase):
    def test_validator_rejects_malformed_or_unbounded_commands(self):
        """验证动作验证器拒绝无效字段及超出限额的命令。"""
        for node in (
            {"op": "exec", "code": "print(1)"},
            {"op": "wait", "seconds": 1000},
            {"op": "wave", "intensity": float("nan")},
            {"op": "wave", "target": 42},
            {"op": "drag", "actor": "partner", "target": "partner"},
            {"op": "drag", "hold": "yes"},
            {"op": "carry", "hold": True},
        ):
            with self.subTest(node=node), self.assertRaises(ValueError):
                validate_policy(node)
        with self.assertRaisesRegex(ValueError, "节点"):
            validate_policy({"op": "sequence", "steps": [{"op": "nod"}]*64})

    def test_repeat_rejects_invalid_counts_and_excessive_expansion(self):
        """验证循环次数和展开后的规模不能超过策略限制。"""
        for count in (0, -1, 17, True, 2., "2", None):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "count"):
                validate_policy({"op": "repeat", "count": count, "body": {"op": "nod"}})
        with self.assertRaisesRegex(ValueError, "展开"):
            validate_policy({"op": "repeat", "count": 16, "body": {
                "op": "repeat", "count": 16, "body": {"op": "wait", "seconds": 0},
            }})

    def test_can_start_validates_the_same_actions_as_execution(self):
        """验证预检查和动作执行使用相同的动作参数规则。"""
        actions = (
            {"op": "nod"}, {"op": "wave", "target": "home", "duration_s": .5, "intensity": .4},
            {"op": "drag"}, {"op": "carry", "actor": "home"}, {"op": "high_five"},
            {"op": "pickup", "actor": "partner"},
        )
        for action in actions:
            with self.subTest(action=action):
                program = validate_policy({"op": "if", "condition": {"op": "can_start", "action": action},
                                           "then": action})
                self.assertEqual(program["condition"]["action"], program["then"])

    def test_predicate_validation_rejects_malformed_trees_and_counts_nested_nodes(self):
        """验证条件节点的结构限制和递归节点数限制。"""
        fact = {"op": "has_fallen_item"}
        invalid_conditions = (
            {"op": "all", "conditions": []}, {"op": "any", "conditions": fact}, {"op": "not"},
            {"op": "not", "condition": fact, "extra": 1}, {"op": "script"},
            {"op": "can_start"}, {"op": "can_start", "action": {"op": "wait", "seconds": .1}},
            {"op": "can_start", "action": {"op": "sequence", "steps": [{"op": "nod"}]}},
            {"op": "can_start", "action": {"op": "nod", "duration_s": 10}},
        )
        for condition in invalid_conditions:
            with self.subTest(condition=condition), self.assertRaises(ValueError):
                validate_policy({"op": "if", "condition": condition, "then": {"op": "nod"}})

        too_deep = fact
        for _ in range(8):
            too_deep = {"op": "not", "condition": too_deep}
        for condition in (too_deep, {"op": "all", "conditions": [fact]*63}):
            with self.assertRaisesRegex(ValueError, "过于复杂"):
                validate_policy({"op": "if", "condition": condition, "then": {"op": "nod"}})

        check = {"op": "can_start", "action": {"op": "pickup"}}
        program = {"op": "repeat", "count": 16, "body": {
            "op": "if", "condition": {"op": "all", "conditions": [check]*7}, "then": {"op": "nod"},
        }}
        with self.assertRaisesRegex(ValueError, "展开"):
            validate_policy(program)

    def test_boolean_predicates_short_circuit_and_recheck_live_state(self):
        """验证布尔条件短路求值，并在下一轮按角色实时状态重新检查。"""
        action = {"op": "high_five", "actor": "home", "target": "partner"}
        program = validate_policy({"op": "repeat", "count": 2, "body": {
            "op": "if", "condition": {"op": "all", "conditions": [
                {"op": "can_start", "action": action},
                {"op": "any", "conditions": [
                    {"op": "not", "condition": {"op": "has_fallen_item"}},
                    {"op": "can_start", "action": {"op": "nod"}},
                ]},
            ]}, "then": {"op": "wave"}, "else": {"op": "nod"},
        }})
        roles = {alias: object() for alias in ("self", "home", "partner")}
        checked = []
        ready = True

        def check(node, bindings):
            """记录原子条件的求值次序，并用可变的测试状态决定结果。"""
            self.assertIs(bindings, roles)
            checked.append(node["op"])
            if node["op"] == "can_start":
                self.assertEqual(node["action"], action)
                return ready
            if node["op"] == "has_fallen_item":
                return False
            self.fail(f"unexpected predicate: {node}")

        runner = PolicyRunner(program, roles, lambda node, bindings: ActionReceipt(node), check)
        self.assertEqual(runner.participants, set(roles.values()))
        runner.advance(0.)
        self.assertEqual(runner.receipt.action["op"], "wave")
        self.assertEqual(checked, ["can_start", "has_fallen_item"])
        ready = False
        runner.receipt.status = "completed"
        runner.advance(0.)
        self.assertEqual(runner.receipt.action["op"], "nod")
        self.assertEqual(checked, ["can_start", "has_fallen_item", "can_start"])

    def test_repeat_rechecks_guards_waits_for_receipts_and_stops_on_interrupt(self):
        """验证循环重查条件、等待每个回执，并在动作中断时停止。"""
        program = validate_policy({"op": "repeat", "count": 3, "body": {
            "op": "if", "condition": {"op": "can_start", "action": {"op": "wave", "actor": "home"}},
            "then": {"op": "wave", "actor": "home"}, "else": {"op": "nod"},
        }})
        roles = {"self": object(), "home": object()}
        started = []
        available = True

        def start(node, roles):
            """记录本次执行的动作和绑定角色，并返回可由测试推进的回执。"""
            started.append((node["op"], roles[node["actor"]]))
            return ActionReceipt(node)

        runner = PolicyRunner(program, roles, start, lambda node, roles: available)
        self.assertEqual(runner.participants, set(roles.values()))
        runner.advance(0.)
        available = False
        runner.advance(2.)
        self.assertEqual(started, [("wave", roles["home"])])
        runner.receipt.status = "completed"
        runner.advance(0.)
        self.assertEqual(started, [("wave", roles["home"]), ("nod", roles["self"])])
        runner.receipt.status = "interrupted"
        runner.advance(0.)
        runner.advance(0.)
        self.assertEqual(runner.status, "interrupted")
        self.assertEqual(len(started), 2)

    def test_nested_repeat_completes_after_exactly_the_requested_iterations(self):
        """验证嵌套循环只执行指定次数后完成。"""
        program = validate_policy({"op": "repeat", "count": 3, "body": {
            "op": "repeat", "count": 2, "body": {"op": "nod"},
        }})
        runner = PolicyRunner(program, {"self": object()}, lambda node, roles: ActionReceipt(node), None)
        for _ in range(6):
            runner.advance(0.)
            self.assertEqual(runner.status, "running")
            runner.receipt.status = "completed"
        runner.advance(0.)
        self.assertEqual(runner.status, "completed")

    def test_condition_uses_live_state_and_wait_starts_after_action_completes(self):
        """验证动作结束后才开始等待，且分支使用执行时的实时条件。"""
        program = validate_policy({"op": "sequence", "steps": [
            {"op": "wave"}, {"op": "wait", "seconds": .2},
            {"op": "if", "condition": {"op": "can_start", "action": {"op": "high_five"}},
             "then": {"op": "high_five"}, "else": {"op": "nod"}},
        ]})
        available = True
        started = []

        def start(node, roles):
            """记录已启动的动作，并提供供测试设置完成状态的回执。"""
            started.append(node["op"])
            return ActionReceipt(node)

        runner = PolicyRunner(program, {"self": object(), "partner": object()}, start,
                              lambda node, roles: available)
        runner.advance(0.)
        runner.advance(1.)
        self.assertEqual(started, ["wave"])
        runner.receipt.status = "completed"
        runner.advance(.01)
        runner.advance(.18)
        self.assertEqual(started, ["wave"])
        available = False
        runner.advance(.03)
        self.assertEqual(started, ["wave", "nod"])
        runner.receipt.status = "completed"
        runner.advance(0.)
        self.assertEqual(runner.status, "completed")

    def test_attempt_falls_back_only_when_the_primary_is_unavailable(self):
        """验证主动作无法开始时才尝试备用动作。"""
        program = validate_policy({"op": "attempt", "action": {"op": "high_five"}, "else": {"op": "nod"}})
        roles = {"self": object(), "partner": object()}
        for available in (True, False):
            with self.subTest(available=available):
                started = []

                def start(node, roles):
                    """模拟主动作是否可启动，并记录尝试过的动作。"""
                    started.append(node["op"])
                    if node["op"] == "high_five" and not available:
                        return None
                    return ActionReceipt(node)

                runner = PolicyRunner(program, roles, start, None)
                runner.advance(0.)
                runner.advance(1.)
                self.assertEqual(started, ["high_five"] if available else ["high_five", "nod"])
                expected = "interrupted" if available else "completed"
                runner.receipt.status = expected
                runner.advance(0.)
                self.assertEqual(runner.status, expected)
                self.assertEqual(started, ["high_five"] if available else ["high_five", "nod"])

    def test_attempt_without_fallback_skips_action_and_unavailable_fallback_rejects(self):
        """验证无备用时跳过无法开始的主动作，有备用但无法开始时拒绝执行。"""
        action = {"op": "carry"}
        options = ({"op": "attempt", "action": action},
                   {"op": "attempt", "action": action, "else": {"op": "nod"}})
        for node, expected in zip(options, ("completed", "rejected")):
            runner = PolicyRunner(validate_policy(node), {"self": object(), "partner": None},
                                  lambda node, roles: None, None)
            runner.advance(0.)
            self.assertEqual(runner.status, expected)

    def test_attempt_counts_both_actions_in_the_execution_limit(self):
        """验证主动作与备用动作都计入策略执行限额。"""
        node = {"op": "attempt", "action": {"op": "drag"}, "else": {"op": "nod"}}
        with self.assertRaisesRegex(ValueError, "展开"):
            validate_policy({"op": "repeat", "count": 16, "body": {"op": "repeat", "count": 6, "body": node}})
