#!/usr/bin/env python3
"""Where this installation's personal data lives.

The engine is shared and the data is not. Every personal path resolves through here,
so a second person points at their own directory and nothing else changes.

Resolution order, first hit wins:

  1. JOB_HUNT_PROFILE in the environment. This is how the suites and `make doctor`
     point at a throwaway profile without touching a real one, and how someone runs
     two profiles out of one checkout.
  2. [profile] dir in engine.toml at the repo root.
  3. `profile/` beside the engine.

The profile lives INSIDE the checkout on purpose. The linter walks the filesystem
rather than asking git what is tracked, so a gitignored directory here is still
linted; a profile parked outside the tree would silently stop being checked, which
is the failure this repo spends most of its machinery preventing.

What is personal, and therefore lives in the profile:

    writing-rules.toml      the rules are one person's preferences, not laws
    content/                portfolio, contacts, per-role write-ups, hunter ledger
    templates/              the master resume, which holds real entries
    job-content/            every application, its record and its artifacts
    .env                    API keys
    profile.toml            name, school, graduation, the facts CLAUDE.md used to
                            state inline

Nothing else moves. scripts, tests, the Makefile, the gate, the linter and the docs
are the engine, and two people share them unchanged.
"""
import os

ENGINE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ENGINE_CONFIG = "engine.toml"
EXAMPLE_DIR = "profile.example"
CONFIG_NAME = "writing-rules.toml"
PROFILE_FACTS = "profile.toml"


class ProfileMissing(SystemExit):
    """Raised as a message, not a traceback.

    A stranger's first run fails here, and a stack trace at that moment teaches them
    nothing about what to do next.
    """


def _declared_dir():
    path = os.path.join(ENGINE_ROOT, ENGINE_CONFIG)
    if not os.path.exists(path):
        return None
    import tomllib
    with open(path, "rb") as f:
        return (tomllib.load(f).get("profile") or {}).get("dir")


def profile_dir(required=True):
    """-> absolute path to the active profile directory."""
    said = os.environ.get("JOB_HUNT_PROFILE") or _declared_dir() or "profile"
    path = said if os.path.isabs(said) else os.path.join(ENGINE_ROOT, said)
    if required and not os.path.isdir(path):
        raise ProfileMissing(
            f"no profile directory at {path}\n"
            f"\n"
            f"This checkout is the engine; your resume, contacts and applications\n"
            f"live in a profile directory that is never committed.\n"
            f"\n"
            f"    make setup        creates one from {EXAMPLE_DIR}/ and says what to fill in\n"
            f"\n"
            f"Already have one elsewhere? Point at it with JOB_HUNT_PROFILE=/path,\n"
            f"or set [profile] dir in {ENGINE_CONFIG}.")
    return path


def profile_path(*parts, required=True):
    return os.path.join(profile_dir(required=required), *parts)


def config_path(required=True):
    return profile_path(CONFIG_NAME, required=required)


def facts_path(required=True):
    return profile_path(PROFILE_FACTS, required=required)


def env_path(required=True):
    return profile_path(".env", required=required)


def example_dir():
    return os.path.join(ENGINE_ROOT, EXAMPLE_DIR)


def load_facts(required=True):
    """-> the person-specific facts CLAUDE.md used to hardcode.

    Returns {} when the file is absent and required is False, so `make doctor` can
    report a missing profile rather than dying inside a helper.
    """
    path = facts_path(required=required)
    if not os.path.exists(path):
        if required:
            raise ProfileMissing(
                f"no {PROFILE_FACTS} in the profile at {profile_dir()}\n"
                f"Copy it from {EXAMPLE_DIR}/{PROFILE_FACTS} and fill it in, or run "
                f"make setup.")
        return {}
    import tomllib
    with open(path, "rb") as f:
        return tomllib.load(f)


def rel_to_engine(path):
    """Paths are reported relative to the checkout when they sit inside it."""
    try:
        return os.path.relpath(path, ENGINE_ROOT)
    except ValueError:
        return path
