"""Mock wiring starts, processes two commands, and stops."""

from main import main


def test_mock_integration(capsys):
    main()
    output = capsys.readouterr().out.splitlines()
    assert [line.split(':')[0] for line in output] == ['DISPATCHED', 'CONFIRMED', 'REJECTED']
    assert 'Insufficient elixir' in output[-1]
