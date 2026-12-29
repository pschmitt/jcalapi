import os
import re
import shutil
import subprocess

import pytest

from jcalapi import cli
from jcalapi.client import BACKENDS, WEEKDAYS

DAYS = ["today", "tomorrow", "yesterday", "week", "next-week", *WEEKDAYS]


def script(shell, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--completions", shell])
    assert not e.value.code
    return capsys.readouterr().out


@pytest.fixture
def run(tmp_path, capsys):
    """Run code in a shell that has the completions and a fake jcal."""
    fake = tmp_path / "jcal"
    fake.write_text(
        "#!/bin/sh\n"
        '[ "$1" = calendars ] || exit 1\n'
        "printf 'google\\tTeam: Ops\\ngoogle\\tWork\\nexchange\\t%s\\n' "
        '"${2:-Family}"\n'
    )
    fake.chmod(0o755)

    def run(shell, code):
        if not shutil.which(shell):
            pytest.skip(f"{shell} is not installed")
        path = tmp_path / cli.COMPLETIONS[shell]
        path.write_text(script(shell, capsys))
        res = subprocess.run(
            [shell, "-c", code],
            env={
                "PATH": f"{tmp_path}:{os.environ['PATH']}",
                "HOME": str(tmp_path),
                "TERM": "xterm",
                "FILE": str(path),
                "DIR": str(tmp_path),
            },
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, res.stderr
        return res.stdout

    return run


@pytest.mark.parametrize("shell", sorted(cli.COMPLETIONS))
def test_nothing_is_missing(shell, capsys):
    text = script(shell, capsys)
    words = set(re.findall(r"[\w-]+", text))
    for action in cli.build_parser()._actions:
        for option in action.option_strings:
            if shell == "fish":
                flag = "-l" if option.startswith("--") else "-s"
                assert f" {flag} {option.lstrip('-')} " in text
            else:
                assert option in words or f"{option}+" in text, option
    # The short forms of commands and days are left out on purpose
    assert words >= {*cli.COMMANDS.values(), *DAYS, *BACKENDS}


@pytest.mark.parametrize(
    "words, expected",
    [
        (["rel"], ["reload"]),
        (["to"], ["today", "tomorrow"]),
        (["reload", ""], ["google", "exchange", "confluence"]),
        (["-c", "Work", "reload", "g"], ["google"]),
        (["today", ""], []),
        (["--js"], ["--json"]),
        (["-c", "W"], ["Work"]),
        (["--calendar", "=", "T"], ["Team:\\ Ops"]),
        (
            ["-u", "http", ":", "//x", ":", "1", "-c", "--"],
            ["--url=http://x:1"],
        ),
        (["-u", "http", ":", "//x", ":", "1", "rel"], ["reload"]),
    ],
)
def test_bash(run, words, expected):
    typed = " ".join(f"'{x}'" for x in ["jcal", *words])
    line = "jcal " + " ".join(words).replace(" : ", ":")
    out = run(
        "bash",
        f'. "$FILE"; COMP_WORDS=({typed}); COMP_CWORD={len(words)}; '
        f"COMP_LINE='{line}'; _jcal; "
        '[ ${#COMPREPLY[@]} = 0 ] || printf "%s\\n" "${COMPREPLY[@]}"',
    )
    assert out.splitlines() == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        ("rel", ["reload"]),
        ("reload ", ["confluence", "exchange", "google"]),
        ("today ", []),
        ("-c ", ["Family", "Team: Ops", "Work"]),
        (
            "-u http://x:1 -c ",
            ["--url=http://x:1", "Team: Ops", "Work"],
        ),
    ],
)
def test_fish(run, line, expected):
    out = run("fish", f'source "$FILE"; complete -C "jcal {line}"')
    assert sorted(x.split("\t")[0] for x in out.splitlines()) == expected


ZSH = r"""
zmodload zsh/zpty
zpty -b z zsh -f -i
wait_for() {
  local part text
  repeat 50
  do
    while zpty -r -t z part; do text+=$part; done
    [[ $text == *$1* ]] && break
    sleep 0.1
  done
  print -r -- "$text"
}
zpty -w z "bindkey -e; PS1=; path=($DIR \$path); fpath=($DIR \$fpath); \
autoload -Uz compinit; \
compinit -u -d $DIR/dump; LISTMAX=0; stty cols 200 rows 100; echo REA''DY"
wait_for READY >/dev/null
zpty -w -n z "jcal $LINE"$'\t'
wait_for $WANT
zpty -d z
"""


@pytest.mark.parametrize(
    "line, expected",
    [
        ("", ["tomorrow", "next one, ", "reload", "fetch the calendars"]),
        ("+", ["+30"]),
        ("reload ", ["google", "exchange", "confluence"]),
        ("-c ", ["Team: Ops", "Family", "Work"]),
        ("-u http://x:1 -c ", ["--url=http://x:1"]),
        ("--", ["--json", "print short JSON", "--calendar"]),
    ],
)
def test_zsh(run, line, expected):
    out = run("zsh", f"LINE='{line}' WANT='{expected[-1]}'\n{ZSH}")
    for text in expected:
        assert text in out
    assert "command not found" not in out
