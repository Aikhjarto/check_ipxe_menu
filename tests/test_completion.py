"""Tests for the bash completion in completions/check_ipxe_menu."""
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLUGIN = os.path.join(ROOT, "check_ipxe_menu")
COMPLETION = os.path.join(ROOT, "completions", "check_ipxe_menu")


def complete(*words, command="check_ipxe_menu"):
    """The candidates bash offers for the last of words, which may be empty."""
    words = (command,) + words
    script = 'source "$1"; shift; COMP_WORDS=("$@"); COMP_CWORD=$(($# - 1)); ' \
             '$(complete -p "$1" | sed -E "s/.*-F ([^ ]+) .*/\\1/"); printf "%s\\n" "${COMPREPLY[@]}"'
    result = subprocess.run(["bash", "-c", script, "bash", COMPLETION] + list(words),
                            capture_output=True, text=True, check=True)
    return [line for line in result.stdout.split("\n") if line]


def help_words():
    """The option strings --help lists (argparse repeats the metavar before Python 3.13)."""
    text = subprocess.run([sys.executable, "-B", PLUGIN, "--help"], capture_output=True, text=True,
                          check=True).stdout
    words = set()
    for line in text.split("\n"):
        match = re.match(r"  (-\S.*?)(?:\s{2,}|$)", line)
        if match:
            words.update(re.findall(r"(?:^|, )(-{1,2}[^\s,=\[]+)", match.group(1)))
    return words


@unittest.skipUnless(shutil.which("bash"), "bash is not installed")
class CompletionTests(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash", "-n", COMPLETION], check=True)

    def test_offers_exactly_the_options_of_help(self):
        self.assertEqual(set(complete("")), help_words())

    def test_option_prefix(self):
        self.assertEqual(complete("--ins"), ["--insecure"])
        self.assertEqual(complete("--d"), ["--define", "--dir-file"])

    def test_no_candidates_for_values(self):
        for option in ("-u", "--url", "-t", "--timeout", "-D", "--define", "--dir-file", "--also"):
            self.assertEqual(complete(option, ""), [], option)
            self.assertEqual(complete(option, "=", ""), [], option)


if __name__ == "__main__":
    unittest.main()
