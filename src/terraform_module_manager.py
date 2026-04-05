"""
Terraform Module Manager — Registry, validation, and compliance checks
for reusable Terraform modules in Azure health tech environments.
"""
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ModuleStatus(Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    PUBLISHED = "published"
    DEPRECATED = "deprecated"


class ComplianceLevel(Enum):
    HEALTHTECH_BASIC = "healthtech_basic"
    HEALTHTECH_STANDARD = "healthtech_standard"
    HEALTHTECH_STRICT = "healthtech_strict"


REQUIRED_TAGS = {"environment", "project", "owner", "cost_centre"}
HEALTHTECH_REQUIRED_TAGS = {"data_classification", "compliance_scope"}

BANNED_RESOURCES = [
    "azurerm_public_ip",  # Must use Private Endpoints in health tech
]

REQUIRED_PROVIDERS = {
    "azurerm": {"version": ">=3.0"},
}


@dataclass
class TerraformModule:
    name: str
    version: str
    description: str
    source_path: str
    provider: str = "azurerm"
    status: ModuleStatus = ModuleStatus.DRAFT
    compliance_level: ComplianceLevel = ComplianceLevel.HEALTHTECH_BASIC
    variables: Dict[str, dict] = field(default_factory=dict)
    outputs: Dict[str, str] = field(default_factory=dict)
    tags: Dict[str, str] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)


class ModuleRegistry:
    """Registry for managing Terraform modules with version control."""

    def __init__(self):
        self._modules: Dict[str, Dict[str, TerraformModule]] = {}

    def register(self, module: TerraformModule) -> bool:
        if not self._validate_name(module.name):
            raise ValueError(f"Invalid module name: {module.name}")
        if not self._validate_version(module.version):
            raise ValueError(f"Invalid version format: {module.version}")
        if module.name not in self._modules:
            self._modules[module.name] = {}
        if module.version in self._modules[module.name]:
            raise ValueError(f"Module {module.name}@{module.version} already exists")
        self._modules[module.name][module.version] = module
        return True

    def get(self, name: str, version: Optional[str] = None) -> Optional[TerraformModule]:
        if name not in self._modules:
            return None
        if version is None:
            versions = sorted(self._modules[name].keys(), key=self._version_key)
            return self._modules[name][versions[-1]] if versions else None
        return self._modules[name].get(version)

    def list_modules(self) -> List[str]:
        return sorted(self._modules.keys())

    def list_versions(self, name: str) -> List[str]:
        if name not in self._modules:
            return []
        return sorted(self._modules[name].keys(), key=self._version_key)

    def deprecate(self, name: str, version: str) -> bool:
        module = self.get(name, version)
        if module is None:
            return False
        module.status = ModuleStatus.DEPRECATED
        return True

    def delete(self, name: str, version: str) -> bool:
        if name not in self._modules or version not in self._modules[name]:
            return False
        del self._modules[name][version]
        if not self._modules[name]:
            del self._modules[name]
        return True

    def search(self, query: str) -> List[TerraformModule]:
        results = []
        query_lower = query.lower()
        for name, versions in self._modules.items():
            for mod in versions.values():
                if (query_lower in mod.name.lower() or
                    query_lower in mod.description.lower()):
                    results.append(mod)
        return results

    @staticmethod
    def _validate_name(name: str) -> bool:
        return bool(re.match(r'^[a-z][a-z0-9_-]{2,63}$', name))

    @staticmethod
    def _validate_version(version: str) -> bool:
        return bool(re.match(r'^\d+\.\d+\.\d+$', version))

    @staticmethod
    def _version_key(v: str):
        return tuple(int(x) for x in v.split('.'))


class ModuleValidator:
    """Validates Terraform modules against health tech compliance rules."""

    def validate(self, module: TerraformModule) -> Dict[str, any]:
        errors = []
        warnings = []

        # Name validation
        if not ModuleRegistry._validate_name(module.name):
            errors.append(f"Invalid module name: {module.name}")

        # Version validation
        if not ModuleRegistry._validate_version(module.version):
            errors.append(f"Invalid version: {module.version}")

        # Tag validation
        tag_result = self._validate_tags(module)
        errors.extend(tag_result["errors"])
        warnings.extend(tag_result["warnings"])

        # Compliance validation
        compliance_result = self._validate_compliance(module)
        errors.extend(compliance_result["errors"])
        warnings.extend(compliance_result["warnings"])

        # Variable validation
        var_result = self._validate_variables(module)
        errors.extend(var_result["errors"])

        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "module": module.name,
            "version": module.version,
        }

    def _validate_tags(self, module: TerraformModule) -> Dict[str, list]:
        errors = []
        warnings = []
        tag_keys = set(module.tags.keys())
        missing_required = REQUIRED_TAGS - tag_keys
        if missing_required:
            errors.append(f"Missing required tags: {missing_required}")
        if module.compliance_level in (ComplianceLevel.HEALTHTECH_STANDARD,
                                        ComplianceLevel.HEALTHTECH_STRICT):
            missing_ht = HEALTHTECH_REQUIRED_TAGS - tag_keys
            if missing_ht:
                errors.append(f"Missing health tech tags: {missing_ht}")
        for key, value in module.tags.items():
            if not value or not value.strip():
                warnings.append(f"Tag '{key}' has empty value")
        return {"errors": errors, "warnings": warnings}

    def _validate_compliance(self, module: TerraformModule) -> Dict[str, list]:
        errors = []
        warnings = []
        if module.compliance_level == ComplianceLevel.HEALTHTECH_STRICT:
            if not module.description or len(module.description) < 20:
                errors.append("Strict compliance requires description >= 20 chars")
            if not module.outputs:
                warnings.append("Strict compliance recommends defining outputs")
        return {"errors": errors, "warnings": warnings}

    def _validate_variables(self, module: TerraformModule) -> Dict[str, list]:
        errors = []
        for var_name, var_def in module.variables.items():
            if "type" not in var_def:
                errors.append(f"Variable '{var_name}' missing type definition")
            if "description" not in var_def:
                errors.append(f"Variable '{var_name}' missing description")
        return {"errors": errors}


class RemoteStateConfig:
    """Manages Terraform remote state configuration for Azure Storage backend."""

    def __init__(self, resource_group: str, storage_account: str,
                 container: str, use_oidc: bool = True):
        self.resource_group = resource_group
        self.storage_account = storage_account
        self.container = container
        self.use_oidc = use_oidc
        self._workspaces: Dict[str, dict] = {}

    def add_workspace(self, name: str, key_prefix: str,
                      variables_file: Optional[str] = None) -> bool:
        if not re.match(r'^[a-z][a-z0-9_-]{1,31}$', name):
            raise ValueError(f"Invalid workspace name: {name}")
        if name in self._workspaces:
            return False
        self._workspaces[name] = {
            "key_prefix": key_prefix,
            "variables_file": variables_file,
        }
        return True

    def get_workspace(self, name: str) -> Optional[dict]:
        return self._workspaces.get(name)

    def list_workspaces(self) -> List[str]:
        return sorted(self._workspaces.keys())

    def remove_workspace(self, name: str) -> bool:
        if name not in self._workspaces:
            return False
        del self._workspaces[name]
        return True

    def generate_backend_config(self, workspace: str) -> Optional[dict]:
        ws = self._workspaces.get(workspace)
        if ws is None:
            return None
        return {
            "backend": "azurerm",
            "config": {
                "resource_group_name": self.resource_group,
                "storage_account_name": self.storage_account,
                "container_name": self.container,
                "key": f"{ws['key_prefix']}terraform.tfstate",
                "use_oidc": self.use_oidc,
            }
        }

    def to_json(self) -> str:
        return json.dumps({
            "backend": {
                "type": "azurerm",
                "resource_group": self.resource_group,
                "storage_account": self.storage_account,
                "container": self.container,
                "use_oidc": self.use_oidc,
            },
            "workspaces": self._workspaces,
        }, indent=2)


class DriftDetector:
    """Detects configuration drift between expected and actual state."""

    def __init__(self):
        self._expected_state: Dict[str, dict] = {}
        self._actual_state: Dict[str, dict] = {}

    def set_expected(self, resource_id: str, properties: dict):
        self._expected_state[resource_id] = properties

    def set_actual(self, resource_id: str, properties: dict):
        self._actual_state[resource_id] = properties

    def detect_drift(self) -> Dict[str, any]:
        drifted = []
        missing = []
        extra = []

        for res_id, expected in self._expected_state.items():
            if res_id not in self._actual_state:
                missing.append(res_id)
                continue
            actual = self._actual_state[res_id]
            diff = self._diff_properties(expected, actual)
            if diff:
                drifted.append({"resource": res_id, "differences": diff})

        for res_id in self._actual_state:
            if res_id not in self._expected_state:
                extra.append(res_id)

        return {
            "has_drift": bool(drifted or missing or extra),
            "drifted_resources": drifted,
            "missing_resources": missing,
            "extra_resources": extra,
            "total_expected": len(self._expected_state),
            "total_actual": len(self._actual_state),
        }

    @staticmethod
    def _diff_properties(expected: dict, actual: dict) -> List[dict]:
        diffs = []
        all_keys = set(expected.keys()) | set(actual.keys())
        for key in all_keys:
            exp_val = expected.get(key)
            act_val = actual.get(key)
            if exp_val != act_val:
                diffs.append({
                    "property": key,
                    "expected": exp_val,
                    "actual": act_val,
                })
        return diffs

    def clear(self):
        self._expected_state.clear()
        self._actual_state.clear()
