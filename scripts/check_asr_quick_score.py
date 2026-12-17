"""仅在安装了快测依赖的构建目录运行。"""

import unittest

from asr_quick_score import GROUPS, assess, edits, matched, normalize


class ScoreTest(unittest.TestCase):
    def test_edits(self):
        self.assertEqual(edits("开会", "开"), (1, 1, 0))
        self.assertEqual(edits("开会", "开会吧"), (1, 0, 1))
        self.assertEqual(edits("开会", "散会"), (1, 0, 0))

    def test_numbers(self):
        for a, b in [
            ("七千亿元", "7000億元"),
            ("二十一点零八亿", "21.08亿"),
            ("早上九点", "早上9点"),
            ("二零一二年", "2012年"),
            ("百分之二十五", "25%"),
        ]:
            self.assertEqual(normalize(a), normalize(b))
        self.assertFalse(matched("二千人", "12000人"))
        self.assertNotEqual(normalize("三点五"), normalize("35"))

    def test_micro_and_failure(self):
        rows = []
        for i in range(100):
            group = list(GROUPS)[i % 8]
            ref = "" if group in ("silence", "music") else ("你好" if i else "你好世界")
            rows.append(
                dict(
                    duration=1,
                    group=group,
                    ref=ref,
                    keys=["你好"] if group == "key" else [],
                    runs=[dict(hyp=ref) for _ in range(3)],
                )
            )
        rows[0]["runs"][0] = dict(hyp="", error="异常")
        rows[6]["runs"][2]["hyp"] = "我。"
        summary = assess(dict(rows=rows, rtf=0.1))
        self.assertAlmostEqual(summary["cer"]["clean"], 4 / 28)
        self.assertEqual(summary["failed_samples"], 1)
        self.assertEqual(summary["false"], 1)
        self.assertEqual(summary["unstable"], 2)


if __name__ == "__main__":
    unittest.main()
