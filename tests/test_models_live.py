"""Live model lists (ollama.com library, Hugging Face GGUF): parsing only, no network."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import unittest

from aiws import models


def sib(name, gb):
    return {"rfilename": name, "size": int(gb * 1e9)}


class HfQuants(unittest.TestCase):
    def test_shared_last_shard_is_added_to_every_quant(self):
        # DeepSeek-V4.1 (ISTA): five quant shards + one shared Engram shard "-00006-of-00006"
        s = [sib(f"DS-GSQ-RCO-IQ1_M-0000{i}-of-00006.gguf", 24) for i in range(1, 6)]
        s += [sib(f"DS-GSQ-RCO-IQ2_XS-0000{i}-of-00006.gguf", 31) for i in range(1, 6)]
        s += [sib("DS-Engram-IQ4_NL-00006-of-00006.gguf", 111), sib("mmproj-BF16.gguf", 1)]
        q = models._hf_quants(s)
        self.assertEqual(sorted(q), ["GSQ-RCO-IQ1_M", "GSQ-RCO-IQ2_XS"])
        self.assertEqual(len(q["GSQ-RCO-IQ1_M"]["files"]), 6)
        self.assertAlmostEqual(q["GSQ-RCO-IQ1_M"]["size"] / 1e9, 5 * 24 + 111)

    def test_folders_and_shards_group_and_helpers_skip(self):
        s = [sib("Maya-XS/GLM-Maya-XS-IQ1_S-00001-of-00002.gguf", 40), sib("Maya-XS/GLM-Maya-XS-IQ1_S-00002-of-00002.gguf", 33),
             sib("UD-Q4_K_XL/M-UD-Q4_K_XL-00001-of-00002.gguf", 30), sib("UD-Q4_K_XL/M-UD-Q4_K_XL-00002-of-00002.gguf", 6),
             sib("M-Q8_0.gguf", 9), sib("M-DFlash2.gguf", 1), sib("imatrix_unsloth.gguf", 0.1)]
        q = models._hf_quants(s)
        self.assertEqual(sorted(q), ["Maya-XS", "Q8_0", "UD-Q4_K_XL"])
        self.assertEqual(len(q["Maya-XS"]["files"]), 2)

    def test_incomplete_upload_is_not_offered(self):
        s = [sib("M-Q4_K_M-00001-of-00003.gguf", 40), sib("M-Q4_K_M-00002-of-00003.gguf", 40)]
        self.assertEqual(models._hf_quants(s), {})

    def test_pick_keeps_a_spread(self):
        labels = ["UD-IQ1_S", "UD-IQ1_M", "UD-IQ2_XXS", "UD-IQ2_M", "UD-IQ3_XXS", "UD-Q4_K_XL", "Q5_K_M", "Q6_K", "Q8_0", "BF16"]
        self.assertEqual(models._hf_pick(labels), ["UD-IQ1_S", "UD-IQ2_XXS", "UD-IQ3_XXS", "UD-Q4_K_XL", "Q5_K_M", "Q8_0"])


class LiveSections(unittest.TestCase):
    def sec(self, mid, kind="chat", gb=5.0):
        m = models.Model(mid, mid, "library", kind, gb)
        m.uncensored = bool(models._UNCENSORED.search(mid))
        return models._live_section(m, budget=37)

    def test_live_models_land_under_the_curated_headings(self):
        self.assertEqual(self.sec("qwen3-coder:30b", "code", 19), "code")
        self.assertEqual(self.sec("hf.co/unsloth/Qwen3-VL-8B-GGUF:Q4_K_M", "vision"), "vision")
        self.assertEqual(self.sec("nomic-embed-text-v2:latest", "embed", 0.5), "embed")
        self.assertEqual(self.sec("deepseek-r1:14b"), "reason")
        self.assertEqual(self.sec("hf.co/x/Inkling-2-Mini-Uncensored-GGUF:Q4_K_M"), "uncensored")
        self.assertEqual(self.sec("qwen3:1.7b", gb=1.4), "starter")
        self.assertEqual(self.sec("qwen4:latest", gb=37.0), "general")
        self.assertEqual(self.sec("hf.co/unsloth/GLM-5.3-Flash-GGUF:UD-IQ1_S", gb=93), "big")
        self.assertEqual(self.sec("qwen3-coder:480b", "code", 290), "code")   # type beats size


class StrataPacks(unittest.TestCase):
    def test_every_catalog_pack_downloads_directly(self):
        ids = sorted(m.id for m in models.catalog()[1] if m.backend == "strata")
        self.assertEqual(ids, sorted(models.STRATA_PACKS))
        self.assertTrue(all(models.is_direct(i) for i in ids))
        self.assertFalse(models.is_direct("qwen3:8b"))


class OllamaLibrary(unittest.TestCase):
    def test_parse_sizes_not_pull_counts(self):
        html = ('<li class="x"><a href="/library/qwen4" class="g"><span>qwen4</span><p class="d">New Qwen.</p>'
                '<span class="c">tools</span><span>8b</span><span>35b-a3b</span><span>1.6M</span><span>&nbsp;Pulls</span>'
                '<span>Updated&nbsp;</span><span>yesterday</span></a></li>')
        (e,) = models.parse_library(html)
        self.assertEqual((e["name"], e["sizes"], e["caps"], e["pulls"]), ("qwen4", ["8b", "35b-a3b"], ["tools"], "1.6M"))
        self.assertEqual(models._params_b("35b-a3b"), 35)
        self.assertEqual(models._params_b("8x7b"), 56)
        self.assertAlmostEqual(models._params_b("335m"), 0.335)


if __name__ == "__main__":
    unittest.main()
