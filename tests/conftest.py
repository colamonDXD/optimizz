import os
import sys
import tempfile

# Tests never touch the real database or the network: offline replay, private data dir.
os.environ["OPTUNE_MODE"] = "mock"
os.environ["OPTUNE_DATA"] = tempfile.mkdtemp(prefix="optune_test_")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
