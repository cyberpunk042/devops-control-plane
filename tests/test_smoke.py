"""
Smoke tests — verify the bootstrap is healthy.

These tests ensure the basic scaffolding works:
- Package imports successfully
- CLI entrypoint responds
- Version is set
"""

from click.testing import CliRunner

from devops_control_plane import __version__
from devops_control_plane.main import cli


class TestBootstrap:
    """Verify the project bootstrap is healthy."""

    def test_version_is_set(self):
        """Version string should be defined and non-empty."""
        assert __version__
        assert isinstance(__version__, str)

    def test_cli_help(self):
        """CLI --help should exit cleanly with usage info."""
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "DevOps Control Plane" in result.output

    def test_cli_version(self):
        """CLI --version should print the version."""
        runner = CliRunner()
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert __version__ in result.output

    def test_status_command_exists(self):
        """Status command should be registered and callable."""
        runner = CliRunner()
        result = runner.invoke(cli, ["status"])
        assert result.exit_code == 0

    def test_config_check_command_exists(self):
        """Config check command should be registered and callable."""
        runner = CliRunner()
        result = runner.invoke(cli, ["config", "check"])
        assert result.exit_code == 0

    def test_core_package_imports(self):
        """Core sub-packages should be importable."""
        import devops_control_plane.core
        import devops_control_plane.core.config
        import devops_control_plane.core.engine
        import devops_control_plane.core.models
        import devops_control_plane.core.observability
        import devops_control_plane.core.persistence
        import devops_control_plane.core.reliability
        import devops_control_plane.core.security
        import devops_control_plane.core.services
        import devops_control_plane.core.use_cases
        assert devops_control_plane.core is not None

    def test_adapter_packages_import(self):
        """Adapter sub-packages should be importable."""
        import devops_control_plane.adapters
        import devops_control_plane.adapters.containers
        import devops_control_plane.adapters.languages
        import devops_control_plane.adapters.shell
        import devops_control_plane.adapters.vcs
        assert devops_control_plane.adapters is not None

    def test_ui_packages_import(self):
        """UI sub-packages should be importable."""
        import devops_control_plane.ui
        import devops_control_plane.ui.cli
        import devops_control_plane.ui.web
        assert devops_control_plane.ui is not None
