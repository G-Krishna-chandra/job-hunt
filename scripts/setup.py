#!/usr/bin/env python3
"""Take a fresh clone to a working profile, and say what to fill in.

Everything here is idempotent and refuses to overwrite. Run it twice and the second
run tells you what is still outstanding rather than resetting your work.

It does not install anything. It checks what is missing and names the command,
because a script that installs a TeX distribution behind someone's back is not a
setup script.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

# The schema header for a contacts file. There is deliberately no contacts file in
# profile.example/: it would hold real people gathered from public sources but never
# volunteered, so it is created empty here and never leaves the machine.
CONTACTS_HEADER = '''# Real people. THIS FILE NEVER LEAVES YOUR MACHINE.
#
# It holds names, corporate addresses and profile URLs gathered from public sources.
# Public is not the same as volunteered: none of these people gave you their details
# for this purpose. The whole profile directory is gitignored, this file has no
# counterpart in profile.example/, and it must not be committed, pasted into an
# issue, or shared with a collaborator.
#
# Shape: one key per company, holding a list of people.
#
#   Example Company:
#     - name: Jane Doe
#       kind: engineer          # engineer | recruiter | gtm | product
#       identification: strong  # strong | weak (+ weak_reason)
#       headline: "Staff Engineer on the platform team, Example Company"
#       url: https://www.linkedin.com/in/example/
#       location: Your City
#       mention: the platform work            # <= 40 chars, opens a LinkedIn note
#       # email contacts additionally need all four of these, or the build refuses
#       # rather than emitting a blank:
#       email: jane@example.com
#       verification: verified   # verified | commit-sourced | guess | dead
#       contribution: "the retry logic you added to the ingest client"
#       question: "whether the backoff is per host or global"
#       subject: "retry backoff in the ingest client"
#
# A recruiter needs no contribution or question: their template never names their
# work, because a recruiter's headline already says what they hire for.
'''


def say(msg=""):
    print(msg, flush=True)


def have(cmd):
    return shutil.which(cmd) is not None


def tex_install_hint():
    if sys.platform == "darwin":
        return ("brew install --cask mactex-no-gui"
                "     (or basictex, which is much smaller)")
    if sys.platform.startswith("linux"):
        return "sudo apt-get install texlive-latex-recommended texlive-fonts-extra"
    return "install a TeX distribution that provides pdflatex (MiKTeX on Windows)"


def main():
    say("=" * 72)
    say("SETUP")
    say("=" * 72)
    problems, todo = [], []

    # 1. the renderer. Nothing produces a PDF without it, and the gate asserts the
    #    engine matches the pin, so a missing pdflatex is a hard stop rather than a
    #    degraded mode.
    if have("pdflatex"):
        try:
            first = subprocess.run(["pdflatex", "--version"], capture_output=True,
                                   text=True, timeout=30).stdout.splitlines()[0]
        except Exception:                                       # noqa: BLE001
            first = "version unreadable"
        say(f"  pdflatex      found: {first}")
    else:
        say("  pdflatex      MISSING")
        say(f"                install it with:  {tex_install_hint()}")
        problems.append("pdflatex is not installed, so nothing can render")

    # 2. python version. tomllib is stdlib from 3.11 and the config is TOML.
    if sys.version_info >= (3, 11):
        say(f"  python        {sys.version.split()[0]}")
    else:
        say(f"  python        {sys.version.split()[0]} is too old")
        problems.append("needs Python 3.11 or newer for tomllib")

    # 3. the profile
    example = profile_paths.example_dir()
    target = profile_paths.profile_dir(required=False)
    rel = profile_paths.rel_to_engine(target)
    if os.path.isdir(target):
        say(f"  profile       exists at {rel}/, left alone")
    elif not os.path.isdir(example):
        problems.append(f"no {profile_paths.EXAMPLE_DIR}/ to copy from")
    else:
        shutil.copytree(example, target)
        say(f"  profile       created {rel}/ from {profile_paths.EXAMPLE_DIR}/")

    if os.path.isdir(target):
        contacts = os.path.join(target, "content", "contacts.yaml")
        if not os.path.exists(contacts):
            os.makedirs(os.path.dirname(contacts), exist_ok=True)
            with open(contacts, "w", encoding="utf-8") as f:
                f.write(CONTACTS_HEADER)
            say(f"  contacts      created {rel}/content/contacts.yaml, empty")
        env = os.path.join(target, ".env")
        sample = os.path.join(target, ".env.example")
        if not os.path.exists(env) and os.path.exists(sample):
            shutil.copyfile(sample, env)
            say(f"  .env          created {rel}/.env from the sample, keys blank")

    if problems:
        say()
        for p in problems:
            say(f"  BLOCKED: {p}")
        say()
        say("  Fix the above and run make setup again.")
        return 1

    say()
    say("-" * 72)
    say("FILL THESE IN, IN THIS ORDER")
    say("-" * 72)
    say(f"""
  1. {rel}/profile.toml
     Your name, school, graduation date, work authorisation. The name here is
     what a recruiter reads, so it matches your resume header exactly.

  2. {rel}/templates/master-resume.tex
     Your resume at FINAL wording, every entry you might ever use, delimited by
     `%% ENTRY: <id>` and `%% END ENTRY: <id>`. Tailoring deletes whole entries;
     it never rewrites them. Two pages here is normal. One page is the ceiling
     for a tailored cut, not for this.

  3. {rel}/content/portfolio.yaml
     The same entries as tagged content: ids MUST match the `%% ENTRY` markers.
     This drives which entries a cut keeps, plus the skills line. `used_in` on a
     skill is its provenance: a skill used in nothing can never be emitted, which
     is what stops the keyword line from being padded.

  4. {rel}/writing-rules.toml
     Your rules, not anyone's laws. Banned words, punctuation, caps, letter
     length. Edit freely; the checker reads this file and needs no changes.

  5. {rel}/.env                                             (optional)
     GITHUB_TOKEN and HUNTER_API_KEY. Without them outreach still works, and
     every unverified address stays a labelled guess rather than send-ready.

  6. {rel}/content/contacts.yaml                            (later)
     Real people, added as you research them. NEVER COMMITTED, never shared.

  Then:
      make doctor        what is configured and what is not
      make lint          the rules over your files
""")
    say("-" * 72)
    say("  Nothing here sends anything. It generates and stages; you submit and send.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
