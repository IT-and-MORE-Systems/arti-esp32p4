"""Controls for the persisted Hosted board choice. No IDF or board access."""
import tempfile
import unittest
from pathlib import Path

import board_choice as board


def changed(data, old, new):
    assert data.count(old) == 1
    return data.replace(old, new)


class BoardChoice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = board.accepted()
        cls.lines = cls.base.splitlines()

    def removed(self, data):
        """Indexes of accepted lines missing from data; nothing else may change."""
        kept = data.splitlines()
        missing, j = [], 0
        for i, line in enumerate(self.lines):
            if j < len(kept) and kept[j] == line:
                j += 1
            else:
                missing.append(i)
        self.assertEqual(j, len(kept))
        return missing

    def test_seed_and_effective_drop_only_board_markers(self):
        seed = self.removed(board.seeded(self.base))
        self.assertEqual([self.lines[i + 1] for i in seed], [board.SELECTED])
        effective = self.removed(board.effective(self.base))
        self.assertEqual([self.lines[i + 1] for i in effective], list(board.MEMBERS))
        self.assertTrue(all(self.lines[i] == board.MARKER for i in effective))
        self.assertGreater(self.base.count(b"# default:\r\n"), 5)

    def test_changed_configurations_are_refused(self):
        effective = board.effective(self.base)
        for accepted in (self.base, effective):
            board.check_config(accepted)
        none = changed(changed(effective, b"# CONFIG_ESP_HOSTED_P4_DEV_BOARD_NONE is not set",
                               b"CONFIG_ESP_HOSTED_P4_DEV_BOARD_NONE=y"),
                       b"CONFIG_ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD=y",
                       b"# CONFIG_ESP_HOSTED_P4_DEV_BOARD_FUNC_BOARD is not set")
        clock = changed(effective, b"CONFIG_ESP_HOSTED_HOST_SDIO_CLK_KHZ=40000",
                        b"CONFIG_ESP_HOSTED_HOST_SDIO_CLK_KHZ=20000")
        other = effective.replace(b"# default:\r\n", b"", 1)  # A marker of another symbol.
        partial = board.without_markers(self.base, board.MEMBERS[:4])
        for config in (board.seeded(self.base), none, clock, other, partial):
            with self.subTest(lines=len(config.splitlines())):
                with self.assertRaisesRegex(ValueError, "sdkconfig differs"):
                    board.check_config(config)
        for header in (board.SELECTED_MACRO + b"\n", b"#define CONFIG_ESP_HOSTED_P4_DEV_BOARD_NONE 1\n"):
            with self.assertRaisesRegex(ValueError, "sdkconfig.h differs"):
                board.check_header(header)

    def test_seed_keeps_only_matching_profile_configuration(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work, "sdkconfig-ps-min")
            board.seed(path)
            self.assertEqual(path.read_bytes(), board.seeded(self.base))
            board.seed(path)
            path.write_bytes(board.effective(self.base))
            board.seed(path)
            self.assertEqual(path.read_bytes(), board.effective(self.base))
            path.write_bytes(self.base)  # Fresh-lab result, still default-resolved.
            board.seed(path)
            self.assertEqual(path.read_bytes(), board.seeded(self.base))
            for other in (board.without_markers(self.base, board.MEMBERS[:1]),
                          changed(self.base, b"CONFIG_ESP_HOSTED_HOST_SDIO_CLK_KHZ=40000",
                                  b"CONFIG_ESP_HOSTED_HOST_SDIO_CLK_KHZ=20000")):
                path.write_bytes(other)
                with self.assertRaisesRegex(ValueError, "unmatched existing"):
                    board.seed(path)
                self.assertEqual(path.read_bytes(), other)

    def test_unexpected_choice_layout(self):
        with self.assertRaises(ValueError):
            board.without_markers(board.effective(self.base), (board.SELECTED,))
        with self.assertRaises(ValueError):
            board.without_markers(self.base, (b"CONFIG_ESP_HOSTED_P4_DEV_BOARD_MISSING=y",))


if __name__ == "__main__":
    unittest.main()
