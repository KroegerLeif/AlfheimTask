import sys
import unittest


class TestToolchainSmoke(unittest.TestCase):
    """Minimal smoke test so unittest discovery verifies the Python 3.13 baseline."""

    def test_python_runtime_baseline(self) -> None:
        self.assertGreaterEqual(sys.version_info[:2], (3, 13))


if __name__ == "__main__":
    unittest.main()
