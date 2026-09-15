"""Phase 16 — deployment hardening contract tests.

These tests pin the production-safety properties of the Docker setup:
internal services unexposed, secrets mandatory, non-root containers,
migrations gated before app start, healthchecks everywhere. They parse
the compose files directly (no Docker daemon needed) so they run in CI
and on any machine.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = REPO_ROOT / "docker-compose.yml"
PROD = REPO_ROOT / "docker-compose.prod.yml"
PROD_ENV_EXAMPLE = REPO_ROOT / ".env.production.example"


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that tolerates compose's custom YAML tags (!override, !reset)."""


def _unknown_tag(loader, tag_suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return None


_ComposeLoader.add_multi_constructor("!", _unknown_tag)


@pytest.fixture(scope="module")
def base() -> dict:
    return yaml.load(BASE.read_text(encoding="utf-8"), Loader=_ComposeLoader)


@pytest.fixture(scope="module")
def prod() -> dict:
    return yaml.load(PROD.read_text(encoding="utf-8"), Loader=_ComposeLoader)


@pytest.fixture(scope="module")
def prod_text() -> str:
    return PROD.read_text(encoding="utf-8")


# --- base stack: reliable startup -------------------------------------------------


def test_base_has_one_shot_migrate_service_gating_api_and_worker(base):
    services = base["services"]
    assert "migrate" in services, "dev compose must run migrations as a one-shot service"
    for name in ("api", "worker"):
        condition = services[name].get("depends_on", {}).get("migrate", {}).get("condition")
        assert condition == "service_completed_successfully", (
            f"{name} must start only after migrations succeed"
        )


def test_worker_stop_grace_period_covers_the_poll_interval(base):
    # The worker blocks in BRPOP for up to worker_poll_interval_seconds (5s
    # default) and may be mid-job on stop. Docker's default 10s stop timeout
    # would SIGKILL it; the explicit grace period lets the SIGTERM handler
    # finish the in-flight job and exit cleanly.
    assert base["services"]["worker"].get("stop_grace_period"), (
        "worker needs a stop_grace_period so graceful shutdown can complete"
    )


def test_base_defines_healthchecks_for_every_service(base):
    for name in ("db", "redis", "minio", "api", "worker", "frontend"):
        assert base["services"][name].get("healthcheck"), f"{name} is missing a healthcheck"


# --- production override: network surface -----------------------------------------


@pytest.mark.parametrize("service", ["db", "redis", "minio"])
def test_prod_internal_services_publish_no_host_ports(base, prod, service):
    # The dev file publishes them, which is exactly why the override must clear them.
    assert base["services"][service].get("ports"), (
        f"dev compose no longer publishes {service}; this test lost its purpose"
    )
    assert prod["services"][service].get("ports") == []


def test_prod_port_surface_is_loopback_only_or_empty(prod):
    for name, svc in prod["services"].items():
        for mapping in svc.get("ports") or []:
            published = str(mapping).split(":")[0]
            assert published == "127.0.0.1", f"{name} publishes {mapping} beyond loopback"


def test_prod_publishes_exactly_the_two_user_facing_surfaces(prod_text):
    published = sorted(set(re.findall(r"127\.0\.0\.1:\d+:\d+", prod_text)))
    assert published == ["127.0.0.1:5173:8080", "127.0.0.1:8000:8000"]


# --- production override: secrets -------------------------------------------------


@pytest.mark.parametrize("var", ["JWT_SECRET_KEY", "POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD"])
def test_prod_makes_critical_secrets_mandatory(prod_text, var):
    # ${VAR:?message} makes `docker compose` fail fast when the secret is unset.
    assert f"${{{var}:?" in prod_text


def test_prod_forces_demo_seeding_off(prod_text):
    assert 'SEED_DEMO_USERS: "false"' in prod_text


def test_prod_env_example_keeps_placeholders_only():
    secret_keys = {
        "JWT_SECRET_KEY",
        "POSTGRES_PASSWORD",
        "MINIO_ROOT_PASSWORD",
        "MINIO_ROOT_USER",
        "POSTGRES_USER",
    }
    for line in PROD_ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        if key in secret_keys:
            assert value.startswith("change-me"), f"{key} must stay a placeholder in the example"


# --- non-root containers ----------------------------------------------------------


def test_backend_image_runs_as_non_root():
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "USER app" in dockerfile, "backend image must not run as root"


def test_frontend_image_is_unprivileged_nginx_on_8080():
    dockerfile = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "nginx-unprivileged" in dockerfile, "frontend must use the unprivileged nginx image"
    nginx_conf = (REPO_ROOT / "frontend" / "nginx" / "default.conf").read_text(encoding="utf-8")
    assert "listen 8080" in nginx_conf


# --- hygiene ----------------------------------------------------------------------


def test_real_env_file_stays_untracked_but_example_is_trackable():
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    rules = [
        line.strip() for line in gitignore.splitlines() if line.strip() and not line.strip().startswith("#")
    ]
    assert ".env" in rules, "the real .env must be gitignored"
    assert "!.env.production.example" in rules, "the placeholder example must stay tracked"