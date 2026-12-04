"""Mock wiring starts, processes two commands, and stops."""

from main import main


def test_mock_integration(capsys):
    main()
    assert capsys.readouterr().out.count("OK:") == 2
