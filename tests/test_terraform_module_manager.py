"""Tests for Terraform Module Manager."""
import pytest
from src.terraform_module_manager import (
    TerraformModule, ModuleRegistry, ModuleValidator, ModuleStatus,
    ComplianceLevel, RemoteStateConfig, DriftDetector,
)


@pytest.fixture
def registry():
    return ModuleRegistry()


@pytest.fixture
def valid_module():
    return TerraformModule(
        name="aks-cluster",
        version="1.0.0",
        description="AKS cluster module for health tech platform",
        source_path="modules/aks-cluster",
        tags={"environment": "prod", "project": "healthtech",
              "owner": "platform-team", "cost_centre": "CC001"},
        variables={"cluster_name": {"type": "string", "description": "Cluster name"}},
        outputs={"cluster_id": "The AKS cluster resource ID"},
    )


@pytest.fixture
def validator():
    return ModuleValidator()


@pytest.fixture
def state_config():
    return RemoteStateConfig(
        resource_group="rg-terraform-state",
        storage_account="stterraformstate",
        container="tfstate",
    )


@pytest.fixture
def drift_detector():
    return DriftDetector()


class TestModuleRegistry:
    def test_register_module(self, registry, valid_module):
        assert registry.register(valid_module) is True

    def test_register_duplicate_raises(self, registry, valid_module):
        registry.register(valid_module)
        with pytest.raises(ValueError, match="already exists"):
            registry.register(valid_module)

    def test_register_invalid_name(self, registry):
        mod = TerraformModule(name="Invalid Name!", version="1.0.0",
                              description="bad", source_path="x")
        with pytest.raises(ValueError, match="Invalid module name"):
            registry.register(mod)

    def test_register_invalid_version(self, registry):
        mod = TerraformModule(name="valid-name", version="abc",
                              description="bad", source_path="x")
        with pytest.raises(ValueError, match="Invalid version"):
            registry.register(mod)

    def test_get_latest_version(self, registry):
        for v in ["1.0.0", "1.1.0", "2.0.0"]:
            registry.register(TerraformModule(
                name="test-mod", version=v, description="test", source_path="x"))
        mod = registry.get("test-mod")
        assert mod.version == "2.0.0"

    def test_get_specific_version(self, registry, valid_module):
        registry.register(valid_module)
        mod = registry.get("aks-cluster", "1.0.0")
        assert mod.name == "aks-cluster"

    def test_get_nonexistent(self, registry):
        assert registry.get("nonexistent") is None

    def test_list_modules(self, registry, valid_module):
        registry.register(valid_module)
        assert "aks-cluster" in registry.list_modules()

    def test_list_versions(self, registry):
        for v in ["1.0.0", "1.1.0"]:
            registry.register(TerraformModule(
                name="mod-a", version=v, description="test", source_path="x"))
        versions = registry.list_versions("mod-a")
        assert versions == ["1.0.0", "1.1.0"]

    def test_list_versions_nonexistent(self, registry):
        assert registry.list_versions("nope") == []

    def test_deprecate(self, registry, valid_module):
        registry.register(valid_module)
        assert registry.deprecate("aks-cluster", "1.0.0") is True
        assert registry.get("aks-cluster", "1.0.0").status == ModuleStatus.DEPRECATED

    def test_deprecate_nonexistent(self, registry):
        assert registry.deprecate("nope", "1.0.0") is False

    def test_delete(self, registry, valid_module):
        registry.register(valid_module)
        assert registry.delete("aks-cluster", "1.0.0") is True
        assert registry.get("aks-cluster") is None

    def test_delete_nonexistent(self, registry):
        assert registry.delete("nope", "1.0.0") is False

    def test_search(self, registry, valid_module):
        registry.register(valid_module)
        results = registry.search("aks")
        assert len(results) == 1
        assert results[0].name == "aks-cluster"

    def test_search_by_description(self, registry, valid_module):
        registry.register(valid_module)
        results = registry.search("health tech")
        assert len(results) == 1


class TestModuleValidator:
    def test_valid_module_passes(self, validator, valid_module):
        result = validator.validate(valid_module)
        assert result["valid"] is True
        assert len(result["errors"]) == 0

    def test_missing_required_tags(self, validator):
        mod = TerraformModule(name="test-mod", version="1.0.0",
                              description="test", source_path="x", tags={})
        result = validator.validate(mod)
        assert result["valid"] is False
        assert any("Missing required tags" in e for e in result["errors"])

    def test_healthtech_tags_required_for_standard(self, validator):
        mod = TerraformModule(
            name="test-mod", version="1.0.0", description="test",
            source_path="x",
            compliance_level=ComplianceLevel.HEALTHTECH_STANDARD,
            tags={"environment": "p", "project": "p", "owner": "o", "cost_centre": "c"},
        )
        result = validator.validate(mod)
        assert any("health tech tags" in e for e in result["errors"])

    def test_strict_compliance_short_description(self, validator):
        mod = TerraformModule(
            name="test-mod", version="1.0.0", description="short",
            source_path="x",
            compliance_level=ComplianceLevel.HEALTHTECH_STRICT,
            tags={"environment": "p", "project": "p", "owner": "o",
                  "cost_centre": "c", "data_classification": "phi",
                  "compliance_scope": "hipaa"},
        )
        result = validator.validate(mod)
        assert any("description >= 20" in e for e in result["errors"])

    def test_variable_missing_type(self, validator):
        mod = TerraformModule(
            name="test-mod", version="1.0.0", description="test",
            source_path="x",
            tags={"environment": "p", "project": "p", "owner": "o", "cost_centre": "c"},
            variables={"my_var": {"description": "a var"}},
        )
        result = validator.validate(mod)
        assert any("missing type" in e for e in result["errors"])

    def test_variable_missing_description(self, validator):
        mod = TerraformModule(
            name="test-mod", version="1.0.0", description="test",
            source_path="x",
            tags={"environment": "p", "project": "p", "owner": "o", "cost_centre": "c"},
            variables={"my_var": {"type": "string"}},
        )
        result = validator.validate(mod)
        assert any("missing description" in e for e in result["errors"])


class TestRemoteStateConfig:
    def test_add_workspace(self, state_config):
        assert state_config.add_workspace("dev", "dev/") is True

    def test_add_duplicate_workspace(self, state_config):
        state_config.add_workspace("dev", "dev/")
        assert state_config.add_workspace("dev", "dev/") is False

    def test_invalid_workspace_name(self, state_config):
        with pytest.raises(ValueError):
            state_config.add_workspace("INVALID!", "x/")

    def test_list_workspaces(self, state_config):
        state_config.add_workspace("dev", "dev/")
        state_config.add_workspace("prod", "prod/")
        assert state_config.list_workspaces() == ["dev", "prod"]

    def test_remove_workspace(self, state_config):
        state_config.add_workspace("dev", "dev/")
        assert state_config.remove_workspace("dev") is True
        assert state_config.list_workspaces() == []

    def test_remove_nonexistent(self, state_config):
        assert state_config.remove_workspace("nope") is False

    def test_generate_backend_config(self, state_config):
        state_config.add_workspace("dev", "dev/")
        config = state_config.generate_backend_config("dev")
        assert config["backend"] == "azurerm"
        assert config["config"]["key"] == "dev/terraform.tfstate"

    def test_generate_backend_nonexistent(self, state_config):
        assert state_config.generate_backend_config("nope") is None

    def test_to_json(self, state_config):
        state_config.add_workspace("dev", "dev/")
        j = state_config.to_json()
        import json
        data = json.loads(j)
        assert data["backend"]["type"] == "azurerm"


class TestDriftDetector:
    def test_no_drift(self, drift_detector):
        drift_detector.set_expected("res1", {"sku": "Standard"})
        drift_detector.set_actual("res1", {"sku": "Standard"})
        result = drift_detector.detect_drift()
        assert result["has_drift"] is False

    def test_property_drift(self, drift_detector):
        drift_detector.set_expected("res1", {"sku": "Standard"})
        drift_detector.set_actual("res1", {"sku": "Premium"})
        result = drift_detector.detect_drift()
        assert result["has_drift"] is True
        assert len(result["drifted_resources"]) == 1

    def test_missing_resource(self, drift_detector):
        drift_detector.set_expected("res1", {"sku": "Standard"})
        result = drift_detector.detect_drift()
        assert result["has_drift"] is True
        assert "res1" in result["missing_resources"]

    def test_extra_resource(self, drift_detector):
        drift_detector.set_actual("res1", {"sku": "Standard"})
        result = drift_detector.detect_drift()
        assert result["has_drift"] is True
        assert "res1" in result["extra_resources"]

    def test_clear(self, drift_detector):
        drift_detector.set_expected("res1", {"sku": "Standard"})
        drift_detector.clear()
        result = drift_detector.detect_drift()
        assert result["total_expected"] == 0
