import copy
import json
import re
import unittest

from helpers import ACTION, STEPS


REQUIRED_INPUTS = {
    "wireguard-private-key", "wireguard-address", "wireguard-peer-public-key",
    "wireguard-endpoint", "wireguard-allowed-ips", "ssh-private-key", "ssh-user",
    "ssh-hostname", "ssh-host-ip", "ssh-host-key",
}


def steps_with_expression_outside_env_and_if(steps):
    return [
        step["name"] for step in steps
        if "${{" in json.dumps({k: v for k, v in step.items() if k not in ("env", "if")})
    ]


class ActionMetadataTest(unittest.TestCase):
    def test_expressions_never_reach_shell_scripts(self):
        self.assertEqual(steps_with_expression_outside_env_and_if(ACTION["runs"]["steps"]), [])

    def test_expression_check_detects_an_injected_input(self):
        steps = copy.deepcopy(ACTION["runs"]["steps"])
        target = next(step for step in steps if step["name"] == "Execute SSH command")
        target["run"] = 'ssh host "${{ inputs.command }}"'
        self.assertEqual(steps_with_expression_outside_env_and_if(steps), ["Execute SSH command"])

    def test_every_run_step_uses_bash(self):
        for step in ACTION["runs"]["steps"]:
            if "run" in step:
                with self.subTest(step=step["name"]):
                    self.assertEqual(step.get("shell"), "bash")

    def test_input_names_are_kebab_case(self):
        for name in ACTION["inputs"]:
            with self.subTest(input=name):
                self.assertRegex(name, r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

    def test_required_inputs_are_exactly_the_documented_set(self):
        required = {name for name, spec in ACTION["inputs"].items() if spec.get("required")}
        self.assertEqual(required, REQUIRED_INPUTS)

    def test_referenced_inputs_exist(self):
        text = json.dumps(ACTION["runs"])
        referenced = set(re.findall(r"(?<![A-Za-z0-9_-])inputs\.([A-Za-z0-9_-]+)", text))
        self.assertEqual(referenced - set(ACTION["inputs"]), set())

    def test_cleanup_always_runs(self):
        self.assertEqual(STEPS["Cleanup"]["if"], "always()")

    def test_referenced_step_outputs_are_written_by_their_step(self):
        steps_by_id = {step["id"]: step for step in ACTION["runs"]["steps"] if "id" in step}
        text = json.dumps([[step.get("env"), step.get("if")] for step in ACTION["runs"]["steps"]])
        references = set(re.findall(r"steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)", text))
        self.assertTrue(references)
        for step_id, output in sorted(references):
            with self.subTest(step=step_id, output=output):
                self.assertIn(step_id, steps_by_id)
                self.assertRegex(steps_by_id[step_id]["run"], rf'echo "{re.escape(output)}=.*>> "\$GITHUB_OUTPUT"')


if __name__ == "__main__":
    unittest.main()
