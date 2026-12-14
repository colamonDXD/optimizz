from server.comparison import winning_changes


def test_diff_reconstructs_both_sides_and_preserves_indentation():
    original = "def op(x):\n    x = x + 1\n    return x"
    winning = "import numpy as np\ndef op(x):\n    return np.add(x, 1)"
    run = {"reference": original, "winner": 1, "attempts": [
        {"passed": False, "code": "wrong"}, {"passed": True, "code": winning}]}
    diff = winning_changes(run)
    assert diff["removed"] == 2 and diff["added"] == 2
    assert diff["spans"] == [["insert", 0, 0, 0, 1], ["equal", 0, 1, 1, 2], ["replace", 1, 3, 2, 3]]
    assert winning_changes({**run, "winner": None}) is None
    assert winning_changes({**run, "winner": 0}) is None
    same = winning_changes({**run, "reference": winning})
    assert same["added"] == same["removed"] == 0

