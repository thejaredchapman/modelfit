import tempfile
import unittest
from datetime import date
from pathlib import Path

from modelfit import js_scan, python_scan, rules
from modelfit.callsite import UNKNOWN
from modelfit.catalog import lookup
from modelfit.discover import scan_repo
from modelfit.explain import GUIDES
from modelfit.report import render

TODAY = date(2026, 12, 17)
SAMPLE = Path(__file__).parent.parent / "examples" / "sample_repo"


def py(source, names=None):
    tree = python_scan.parse(source)
    return python_scan.scan(tree, source, "a.py", names or python_scan.collect_model_names(tree))


def js(source):
    return js_scan.scan(source, "a.ts", js_scan.collect_model_names(source))


def call(extra="", model="claude-haiku-4-5", max_tokens=4000):
    return py(
        "import anthropic\n"
        f"r = c.messages.create(model='{model}', max_tokens={max_tokens}, {extra})\n"
    )[0]


def messages(assessment, severity):
    return " ".join(f.message for f in assessment.findings if f.severity == severity)


class CatalogTests(unittest.TestCase):
    def test_spellings_resolve_to_one_model(self):
        for name in (
            "claude-haiku-4-5",
            "claude-haiku-4-5-20251001",
            "global.anthropic.claude-haiku-4-5-20251001-v1:0",
            "claude-haiku-4-5@20251001",
        ):
            self.assertEqual(lookup(name).id, "claude-haiku-4-5", name)
        self.assertEqual(lookup("claude-sonnet-4-0").id, "claude-sonnet-4")
        self.assertEqual(lookup("claude-3-5-sonnet-latest").id, "claude-3-5-sonnet")
        self.assertIsNone(lookup("claude-code"))

    def test_retirement_depends_on_date(self):
        model = lookup("claude-opus-4-5")
        self.assertEqual(model.status(date(2027, 1, 21)), "deprecated")
        self.assertEqual(model.status(date(2027, 1, 22)), "retired")


class PythonScanTests(unittest.TestCase):
    def test_reads_parameters_parsing_and_swallowed_errors(self):
        (site,) = scan_repo(SAMPLE).sites[:1]
        self.assertEqual(site.model, "claude-haiku-4-5-20251001")
        self.assertEqual(site.params["max_tokens"], 16)
        self.assertTrue(site.positional_read)
        self.assertTrue(site.swallows_errors)

    def test_model_from_env_default_on_a_config_attribute(self):
        sites = py(
            "import os\nimport anthropic\n"
            "class Config:\n    model: str = os.getenv('M', 'claude-sonnet-4-6')\n"
            "client.messages.create(model=config.model, max_tokens=10)\n"
        )
        self.assertEqual((sites[0].model, sites[0].model_origin), ("claude-sonnet-4-6", "inferred"))

    def test_ambiguous_names_are_not_guessed(self):
        sites = py(
            "import anthropic\nM='claude-sonnet-4-6'\nM='claude-haiku-4-5'\n"
            "c.messages.create(model=M, max_tokens=10)\n"
        )
        self.assertIsNone(sites[0].model)

    def test_kwargs_are_marked_opaque(self):
        self.assertTrue(py("import anthropic\nc.messages.create(**body)\n")[0].opaque_params)

    def test_other_sdks_are_ignored(self):
        self.assertEqual(py("twilio.messages.create(body='hi', to='x')\n"), [])

    def test_logged_errors_are_not_called_swallowed(self):
        sites = py(
            "import anthropic\ntry:\n    c.messages.create(model='x', max_tokens=1)\n"
            "except Exception:\n    log.exception('failed')\n"
        )
        self.assertFalse(sites[0].swallows_errors)


class JavaScriptScanTests(unittest.TestCase):
    def test_reads_call_and_ignores_comments_and_strings(self):
        source = (
            "import Anthropic from '@anthropic-ai/sdk';\n"
            "// client.messages.create({ model: 'claude-opus-4' })\n"
            "const s = 'x.messages.create({';\n"
            "const r = await client.messages.create({\n"
            "  model: process.env.M || 'claude-haiku-4-5', max_tokens: 1_000,\n"
            "  messages: [{ role: 'user', content: `a ) } ${x}` }, { role: 'assistant' }],\n"
            "  ...rest,\n});\n"
            "return r.content[0].text;\n"
        )
        (site,) = js(source)
        self.assertEqual((site.line, site.model), (4, "claude-haiku-4-5"))
        self.assertEqual(site.params["max_tokens"], 1000)
        self.assertEqual(site.params["messages"][-1]["role"], "assistant")
        self.assertTrue(site.opaque_params)
        self.assertTrue(site.positional_read)

    def test_shorthand_and_variables(self):
        (site,) = js("const model = 'claude-sonnet-4-6';\nc.messages.stream({ model, tools })")
        self.assertEqual(site.model, "claude-sonnet-4-6")
        self.assertIs(site.params["tools"], UNKNOWN)

    def test_empty_catch_is_swallowed(self):
        (site,) = js("try { c.messages.create({ max_tokens: 5 }) } catch (e) { return null }")
        self.assertTrue(site.swallows_errors)


class RuleTests(unittest.TestCase):
    def test_tiny_max_tokens_and_positional_read_block_a_switch(self):
        a = rules.assess(scan_repo(SAMPLE).sites[0], TODAY)
        self.assertEqual(a.verdict, rules.FIX_FIRST)
        self.assertIn("max_tokens=16", messages(a, rules.RISK))
        self.assertIn("content[0]", messages(a, rules.RISK))

    def test_rejected_settings(self):
        a = rules.assess(
            call("temperature=0, thinking={'type': 'enabled', 'budget_tokens': 100}"), TODAY
        )
        self.assertIn("temperature", messages(a, rules.ERROR))
        self.assertIn("budgets", messages(a, rules.ERROR))

    def test_forced_tool_choice_depends_on_target(self):
        extra = "tool_choice={'type': 'any'}"
        self.assertEqual(messages(rules.assess(call(extra), TODAY), rules.ERROR), "")
        sonnet = rules.assess(call(extra, model="claude-sonnet-4-6"), TODAY)
        self.assertIn("tool_choice", messages(sonnet, rules.ERROR))

    def test_verdicts(self):
        verdict = lambda **kw: rules.assess(call(**kw), TODAY).verdict  # noqa: E731
        self.assertEqual(verdict(), rules.BENCHMARK)
        self.assertEqual(verdict(model="claude-opus-4-5"), rules.MUST_MIGRATE)
        self.assertEqual(verdict(model="claude-haiku-5-5"), rules.NO_ACTION)
        self.assertEqual(verdict(model="claude-haiku-5-5", extra="top_k=1"), rules.FIX_NOW)
        self.assertEqual(verdict(model="my-model"), rules.CANT_TELL)


class RepoTests(unittest.TestCase):
    def test_unknown_model_with_hidden_parameters_does_not_look_clean(self):
        (site,) = js("// claude\nc.messages.create({ model: m.id, ...options() })")
        self.assertIn("not checked", messages(rules.assess(site, TODAY), rules.CHECK))

    def test_same_setting_name_in_two_projects_does_not_collide(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for project, model in (("a", "claude-haiku-4-5"), ("b", "claude-opus-4-8")):
                (root / project).mkdir()
                (root / project / "requirements.txt").write_text("anthropic\n")
                (root / project / "config.py").write_text(f"model = '{model}'\n")
                (root / project / "app.py").write_text(
                    "c.messages.create(model=config.model, max_tokens=9)\n"
                )
            found = [s.model for s in scan_repo(root).sites]
        self.assertEqual(found, ["claude-haiku-4-5", "claude-opus-4-8"])

    def test_unknown_model_still_gets_breaking_checks(self):
        (site,) = py("import anthropic\nc.messages.create(model=m, tool_choice={'type': 'tool'})\n")
        a = rules.assess(site, TODAY)
        self.assertEqual(a.verdict, rules.CANT_TELL)
        self.assertIn("tool_choice", messages(a, rules.ERROR))

    def test_env_files_and_vendor_folders_are_never_read(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in (".env", ".env.local", "prod.env", "node_modules/a.js"):
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text("claude-opus-4")
            (root / "config.yaml").write_text("model: claude-opus-4\n")
            result = scan_repo(root)
        self.assertEqual(result.files_read, 1)
        self.assertEqual(result.references, {"claude-opus-4": [("config.yaml", 1)]})

    def test_report_for_sample_repo(self):
        text = render(scan_repo(SAMPLE), "sample_repo", TODAY)
        self.assertIn("summarize.ts:8` — Must migrate", text)
        self.assertIn("router.py:10` — Fix before switching", text)
        self.assertNotIn("Label as billing", text)  # no source code in reports

    def test_detailed_report_explains_every_finding(self):
        scan = scan_repo(SAMPLE)
        short = render(scan, "s", TODAY)
        long = render(scan, "s", TODAY, detailed=True)
        self.assertNotIn("**Why:**", short)
        self.assertIn("**Why:**", long)
        self.assertIn("## Before you switch", long)
        self.assertIn("opus-5-5/migration-guide", long)
        self.assertIn("haiku-5-5/migration-guide", long)
        self.assertNotIn("Label as billing", long)
        for site in scan.sites:
            for finding in rules.assess(site, TODAY).findings:
                self.assertIn(finding.topic, GUIDES, finding.message)

    def test_stale_data_is_flagged(self):
        self.assertIn("more than 60 days old", render(scan_repo(SAMPLE), "s", date(2027, 6, 1)))


if __name__ == "__main__":
    unittest.main()
