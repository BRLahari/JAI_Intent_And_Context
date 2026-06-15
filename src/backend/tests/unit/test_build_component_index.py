"""Tests for the build_component_index.py script."""

import hashlib
import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

import orjson
import pytest


SCRIPT_PATH = Path(__file__).parent.parent.parent.parent / "scripts" / "build_component_index.py"


def load_build_module():
    """Load the build script as a module so tests exercise the checked-in script."""
    import sys

    if not SCRIPT_PATH.exists():
        pytest.skip("build_component_index.py script not found")

    spec = importlib.util.spec_from_file_location("build_component_index", SCRIPT_PATH)
    build_module = importlib.util.module_from_spec(spec)
    sys.modules["build_component_index"] = build_module
    spec.loader.exec_module(build_module)
    return build_module


class TestBuildComponentIndexScript:
    """Tests for the build_component_index.py script."""

    def test_build_script_creates_valid_structure(self):
        """Test that the build script creates a valid index structure."""
        build_module = load_build_module()

        with (
            patch("asyncio.run") as mock_run,
            patch("importlib.metadata.version", return_value="1.0.0.test"),
        ):
            mock_run.return_value = {
                "components": {
                    "TestCategory": {
                        "TestComponent": {
                            "display_name": "Test Component",
                            "description": "A test component",
                            "template": {"code": {"type": "code"}},
                        }
                    }
                }
            }

            index = build_module.build_component_index()

        assert index is not None
        assert "version" in index
        assert "metadata" in index
        assert "entries" in index
        assert "sha256" in index
        assert isinstance(index["entries"], list)

    def test_import_components_forces_full_dynamic_source_loading(self, monkeypatch):
        """Test build-time component import uses LFX_DEV=1 and avoids index/cache loading."""
        build_module = load_build_module()
        monkeypatch.delenv("LFX_DEV", raising=False)

        async def fail_index_or_cache(*_args, **_kwargs):
            msg = "build_component_index should not load from the built-in index or cache"
            raise AssertionError(msg)

        async def dynamic_components(*, target_modules):
            assert target_modules is None
            return {"TestCategory": {"DynamicComponent": {"template": {}}}}

        with (
            patch("lfx.interface.components._load_from_index_or_cache", side_effect=fail_index_or_cache) as index_load,
            patch(
                "lfx.interface.components._load_components_dynamically",
                side_effect=dynamic_components,
            ) as dynamic_load,
        ):
            modules_dict, components_count = build_module._import_components()

        assert modules_dict == {"TestCategory": {"DynamicComponent": {"template": {}}}}
        assert components_count == 1
        index_load.assert_not_called()
        dynamic_load.assert_called_once_with(target_modules=None)
        assert "LFX_DEV" not in os.environ

    def test_import_components_restores_existing_lfx_dev(self, monkeypatch):
        """Test the build script preserves a caller's existing LFX_DEV value."""
        build_module = load_build_module()
        monkeypatch.setenv("LFX_DEV", "openai")

        async def dynamic_components(*, target_modules):
            assert target_modules is None
            return {"TestCategory": {"DynamicComponent": {"template": {}}}}

        with patch("lfx.interface.components._load_components_dynamically", side_effect=dynamic_components):
            build_module._import_components()

        assert os.environ["LFX_DEV"] == "openai"

    def test_build_script_minifies_json(self, tmp_path):
        """Test that the build script can produce minified JSON output for integrity checks."""
        build_module = load_build_module()

        with (
            patch("asyncio.run") as mock_run,
            patch("importlib.metadata.version", return_value="1.0.0.test"),
        ):
            mock_run.return_value = {
                "components": {"TestCategory": {"TestComponent": {"display_name": "Test", "template": {}}}}
            }

            index = build_module.build_component_index()

            json_bytes = orjson.dumps(index, option=orjson.OPT_SORT_KEYS)
            test_file = tmp_path / "test_index.json"
            test_file.write_text(json_bytes.decode("utf-8"), encoding="utf-8")

            content = test_file.read_text()
            lines = content.strip().split("\n")
            assert len(lines) == 1, "JSON should be minified to a single line"

    def test_build_script_sha256_integrity(self):
        """Test that SHA256 hash is correctly calculated after dynamic loading."""
        build_module = load_build_module()

        with (
            patch("asyncio.run") as mock_run,
            patch("importlib.metadata.version", return_value="1.0.0.test"),
        ):
            mock_run.return_value = {"components": {"TestCategory": {"TestComponent": {"template": {}}}}}

            index = build_module.build_component_index()

            index_without_hash = dict(index)
            index_without_hash.pop("sha256")
            payload = orjson.dumps(index_without_hash, option=orjson.OPT_SORT_KEYS)
            expected_hash = hashlib.sha256(payload).hexdigest()

            assert index["sha256"] == expected_hash
            assert index["metadata"] == {"num_components": 1, "num_modules": 1}

    def test_build_script_handles_import_errors(self):
        """Test that build script raises RuntimeError for component import errors."""
        build_module = load_build_module()

        with patch("asyncio.run", side_effect=ImportError("Cannot import")):
            with pytest.raises(RuntimeError, match="Failed to import components: Cannot import"):
                build_module.build_component_index()
