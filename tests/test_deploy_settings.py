"""What the deploys hand each site about the text model at Amazon. Each script is
run as it stands, with a stand-in for gcloud that writes down what it was given."""

import itertools
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
STAGING, PRODUCTION = "deploy-staging.yml", "deploy-gcp.yml"
SET = {
    "DIADI_TEXT_MODEL": "google.gemma-4-31b",
    "DIADI_TEXT_MODEL_URL": "https://bedrock-mantle.us-east-2.api.aws/openai/v1",
    "DIADI_TEXT_MODEL_EFFORT": "none",
    "DIADI_SAFETY_MODEL": "google.gemma-4-26b-a4b",
    "DIADI_BEDROCK_PROJECT": "proj_madeup123",
    "DIADI_TEXT_MODEL_LIVE": "yes",
}
GCLOUD = """#!/bin/bash
if [ "$1 $2" = "secrets describe" ]; then
  case " $MISSING " in *" $3 "*) exit 1 ;; esac
  exit 0
fi
if [ "$1 $2" = "run deploy" ]; then printf '%s\\n' "$@" > "$GIVEN"; fi
"""


def deploy(name, tmp_path, missing="", **changed):
    """(exit code, what it said, what gcloud run deploy was given)."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    # The step that deploys the backend, the only one that names the role.
    (step,) = [s for s in re.split(r"\n(?= +- name:)", text) if "DIADI_AWS_ROLE:latest" in s]
    body = step.split("run: |\n", 1)[1]
    indent = re.match(" +", body)[0]
    # Up to the first line further out: the next job.
    own = itertools.takewhile(lambda n: not n.strip() or n.startswith(indent), body.split("\n"))
    script = textwrap.dedent("\n".join(own))
    script = re.sub(r"\$\{\{.*?\}\}", "made-up", script)
    (tmp_path / "gcloud").write_text(GCLOUD, encoding="utf-8")
    (tmp_path / "gcloud").chmod(0o755)
    given = tmp_path / "given"
    given.unlink(missing_ok=True)
    done = subprocess.run(
        ["bash", "-e", "-c", script],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "GIVEN": str(given),
            "MISSING": missing,
            "GITHUB_OUTPUT": str(tmp_path / "output"),
            **SET,
            **changed,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    return done.returncode, done.stdout, given.read_text() if given.exists() else None


@pytest.mark.parametrize(
    "name, own", [(STAGING, "DIADI_GEMMA_PEOPLE"), (PRODUCTION, "DIADI_GEMMA_PEOPLE_PRODUCTION")]
)
def test_each_site_has_its_own_list_of_people(name, own, tmp_path):
    code, _, given = deploy(name, tmp_path)
    assert code == 0
    assert re.findall(r"DIADI_GEMMA_PEOPLE=(\w+):latest", given) == [own]
    assert "DIADI_SAFETY_MODEL=google.gemma-4-26b-a4b" in given
    # Without its own list nobody's chats go there, whatever the other site has.
    code, said, given = deploy(name, tmp_path, missing=own)
    assert code == 0 and "DIADI_GEMMA_PEOPLE" not in given
    assert f"::warning::Secret {own} not found" in said


@pytest.mark.parametrize("name", [STAGING, PRODUCTION])
@pytest.mark.parametrize("left_out", ["DIADI_TEXT_MODEL", "DIADI_SAFETY_MODEL", "DIADI_BEDROCK_PROJECT"])
def test_a_setting_amazon_needs_stops_the_deploy(name, left_out, tmp_path):
    code, said, given = deploy(name, tmp_path, **{left_out: ""})
    assert code != 0 and given is None
    assert f"::error::{left_out} isn't set" in said


@pytest.mark.parametrize("name", [STAGING, PRODUCTION])
def test_going_back_takes_only_the_address_and_the_model(name, tmp_path):
    code, _, given = deploy(name, tmp_path, DIADI_TEXT_MODEL="", DIADI_TEXT_MODEL_URL="")
    assert code == 0 and "DIADI_AWS_ROLE" not in given


def test_the_live_site_stays_as_it_is_until_told(tmp_path):
    left_out = {"DIADI_TEXT_MODEL_LIVE": "", "DIADI_SAFETY_MODEL": ""}
    code, _, given = deploy(PRODUCTION, tmp_path, **left_out)
    assert code == 0 and "DIADI_AWS_ROLE" not in given and "amazon" not in given.lower()


@pytest.mark.parametrize("live", ["", "no"])
def test_nothing_about_amazon_can_stop_an_ordinary_release(live, tmp_path):
    """With the switch off, whatever is set, half set or missing: the live site
    is deployed, on its usual model, and no list or role is asked for."""
    names = ("DIADI_TEXT_MODEL", "DIADI_TEXT_MODEL_URL", "DIADI_SAFETY_MODEL", "DIADI_BEDROCK_PROJECT")
    nothing = "DIADI_AWS_ROLE DIADI_GEMMA_PEOPLE DIADI_GEMMA_PEOPLE_PRODUCTION"
    for kept in itertools.product((True, False), repeat=len(names)):
        changed = {name: "" for name, keep in zip(names, kept, strict=True) if not keep}
        code, said, given = deploy(PRODUCTION, tmp_path, nothing, DIADI_TEXT_MODEL_LIVE=live, **changed)
        assert code == 0, (changed, said)
        assert "DIADI_AWS_ROLE" not in given and "DIADI_GEMMA_PEOPLE" not in given
        assert "amazon" not in given.lower() and ".aws" not in given


def test_the_live_site_never_reads_stagings_list(tmp_path):
    """Switched on before it has a list of its own: nobody's chats, not staging's."""
    code, said, given = deploy(PRODUCTION, tmp_path, missing="DIADI_GEMMA_PEOPLE_PRODUCTION")
    assert code == 0 and "DIADI_GEMMA_PEOPLE" not in given
    assert "nobody's chats go to Amazon" in said


def test_the_script_run_by_hand_uses_the_live_sites_list_too():
    text = (WORKFLOWS.parents[1] / "scripts" / "deploy_gcp.sh").read_text(encoding="utf-8")
    assert re.findall(r"DIADI_GEMMA_PEOPLE=(\w+):latest", text) == ["DIADI_GEMMA_PEOPLE_PRODUCTION"]
